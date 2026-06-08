import os
import time
import sys
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource

def seed():
    endpoint = os.environ.get("PHOENIX_COLLECTOR_ENDPOINT")
    project_name = os.environ.get("PHOENIX_PROJECT", "release-gate-demo")
    api_key = os.environ.get("PHOENIX_API_KEY")
    
    if not endpoint:
        print("ERROR: PHOENIX_COLLECTOR_ENDPOINT not set in environment.", file=sys.stderr)
        sys.exit(1)
        
    import logging
    logging.basicConfig(level=logging.DEBUG)
    # Silence extremely verbose third-party loggers if needed, but let's keep everything for now
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    
    print(f"Seeding traces to project: {project_name}")
    print(f"Collector Endpoint: {endpoint}")
    
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
        headers["authorization"] = f"Bearer {api_key}"
        headers["api-key"] = api_key
        headers["api_key"] = api_key
        headers["x-project-name"] = project_name
        
    # Arize Phoenix can automatically route traces to the correct project if "openinference.project.name" is specified in Resource
    resource = Resource.create({
        "service.name": "checkout-service",
        "openinference.project.name": project_name
    })
    
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=endpoint, headers=headers)
    processor = BatchSpanProcessor(exporter)
    provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)
    
    tracer = trace.get_tracer(__name__)
    
    # Let's seed 10 correct traces (concurrency behavior: authenticate finishes before fetch_cart_data)
    print("Generating 10 baseline traces (successful, correct ordering)...")
    for i in range(10):
        now_ns = int(time.time() * 1e9)
        
        # Parent span
        parent_ctx = tracer.start_span("process_checkout", start_time=now_ns)
        ctx = trace.set_span_in_context(parent_ctx)
        
        # Child 1: Authenticate (Starts at T=0, ends at T=20ms)
        auth_span = tracer.start_span(
            "authenticate",
            start_time=now_ns + int(1 * 1e6),
            context=ctx
        )
        auth_span.set_attribute("auth.username", f"user_{i}")
        auth_span.set_attribute("auth.status", "success")
        auth_span.end(end_time=now_ns + int(21 * 1e6))
        
        # Child 2: Fetch Cart Data (Starts at T=25ms, ends at T=45ms)
        cart_span = tracer.start_span(
            "fetch_cart_data",
            start_time=now_ns + int(25 * 1e6),
            context=ctx
        )
        cart_span.set_attribute("db.operation", "SELECT")
        cart_span.set_attribute("cart.items_count", 3)
        cart_span.end(end_time=now_ns + int(46 * 1e6))
        
        # Child 3: Process Payment (Starts at T=50ms, ends at T=75ms)
        pay_span = tracer.start_span(
            "process_payment",
            start_time=now_ns + int(50 * 1e6),
            context=ctx
        )
        pay_span.set_attribute("payment.gateway", "stripe")
        pay_span.set_attribute("payment.status", "success")
        pay_span.end(end_time=now_ns + int(76 * 1e6))
        
        # End parent (Ends at T=80ms)
        parent_ctx.end(end_time=now_ns + int(81 * 1e6))
        
        time.sleep(0.05) # small sleep to stagger traces
        
    # Let's seed 5 buggy/race-condition traces (concurrency behavior: fetch_cart_data starts BEFORE authenticate finishes)
    print("Generating 5 release candidate traces containing concurrency trace ordering race-conditions...")
    for i in range(5):
        now_ns = int(time.time() * 1e9)
        
        # Parent span
        parent_ctx = tracer.start_span("process_checkout", start_time=now_ns)
        ctx = trace.set_span_in_context(parent_ctx)
        
        # Child 1: Fetch Cart Data (Starts at T=1ms, ends at T=25ms) - BUG! It runs before auth finishes!
        cart_span = tracer.start_span(
            "fetch_cart_data",
            start_time=now_ns + int(1 * 1e6),
            context=ctx
        )
        cart_span.set_attribute("db.operation", "SELECT")
        cart_span.set_attribute("error", True)
        cart_span.set_attribute("error.message", "UnauthorizedSessionException: Session not authenticated yet")
        # Record exception
        cart_span.record_exception(Exception("Session not authenticated yet"))
        cart_span.set_status(trace.StatusCode.ERROR, "Session not authenticated yet")
        cart_span.end(end_time=now_ns + int(26 * 1e6))
        
        # Child 2: Authenticate (Starts at T=10ms, ends at T=30ms) - starts concurrently/late!
        auth_span = tracer.start_span(
            "authenticate",
            start_time=now_ns + int(10 * 1e6),
            context=ctx
        )
        auth_span.set_attribute("auth.username", f"user_race_{i}")
        auth_span.set_attribute("auth.status", "success") # auth succeeds but too late!
        auth_span.end(end_time=now_ns + int(31 * 1e6))
        
        # Payment is skipped due to exception
        # End parent (Ends at T=35ms)
        parent_ctx.end(end_time=now_ns + int(36 * 1e6))
        
        time.sleep(0.05)
        
    print("Flushing tracer exporter queue...")
    processor.force_flush()
    print("Traces successfully seeded!")

if __name__ == "__main__":
    seed()
