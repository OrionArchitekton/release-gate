// Global State
let currentVerdict = null;
let chosenDecision = null; // What the human decides
let eventSource = null;

// DOM Elements
const btnRun = document.getElementById('btn-run');
const terminal = document.getElementById('terminal-console');
const mcpStatus = document.getElementById('mcp-status');
const badgePulse = document.getElementById('badge-pulse');
const badgeText = document.getElementById('badge-text');

const verdictPlaceholder = document.getElementById('verdict-placeholder');
const verdictDetails = document.getElementById('verdict-details');
const verdictCard = document.getElementById('verdict-card');
const verdictTextBadge = document.getElementById('verdict-text-badge');
const verdictConfidence = document.getElementById('verdict-confidence');
const verdictRationale = document.getElementById('verdict-rationale');
const verdictRisks = document.getElementById('verdict-risks');

const btnGateAgree = document.getElementById('btn-gate-agree');
const btnGateOverride = document.getElementById('btn-gate-override');
const overrideFormGroup = document.getElementById('override-form-group');
const overrideNotes = document.getElementById('override-notes');
const btnSubmitGate = document.getElementById('btn-submit-gate');

const modalSuccess = document.getElementById('modal-success');
const successMessage = document.getElementById('success-message');
const auditDebugDetails = document.getElementById('audit-debug-details');
const btnCloseModal = document.getElementById('btn-close-modal');

// Utility to append logs
function appendLog(text, className = '') {
  const logDiv = document.createElement('div');
  logDiv.className = `terminal-log ${className}`;
  logDiv.innerText = text;
  terminal.appendChild(logDiv);
  terminal.scrollTop = terminal.scrollHeight;
}

// Reset UI state before starting
function resetUI() {
  terminal.innerHTML = '';
  appendLog('> Starting fresh evaluation...', 'log-system');
  mcpStatus.style.display = 'flex';
  badgePulse.className = 'status-pulse running';
  badgeText.innerText = 'EVALUATING';
  
  verdictPlaceholder.style.display = 'flex';
  verdictDetails.style.display = 'none';
  
  overrideFormGroup.style.display = 'none';
  overrideNotes.value = '';
  btnSubmitGate.disabled = true;
  
  btnGateAgree.className = 'btn btn-secondary';
  btnGateOverride.className = 'btn btn-secondary';
  
  currentVerdict = null;
  chosenDecision = null;
}

// Handle Run Button click
btnRun.addEventListener('click', () => {
  if (eventSource) {
    eventSource.close();
  }
  
  resetUI();
  btnRun.disabled = true;
  
  // Connect to SSE stream
  eventSource = new EventSource('/run_sse');
  
  eventSource.onmessage = (event) => {
    try {
      const data = jsonParseOrNull(event.data);
      if (!data) return;
      
      switch (data.type) {
        case 'thought':
          appendLog(`[Gemini Reasoning] ${data.text}`, 'log-thought');
          break;
          
        case 'text':
          appendLog(data.text);
          break;
          
        case 'tool_call':
          data.calls.forEach(call => {
            appendLog(`⚙️ [MCP Tool Request] Executing ${call.name} with arguments: ${JSON.stringify(call.args)}`, 'log-tool');
          });
          break;
          
        case 'tool_response':
          appendLog(`✓ [MCP Tool Response] Success. Captured telemetry payload.`, 'log-tool-response');
          break;
          
        case 'verdict':
          renderVerdict(data.data);
          break;
          
        case 'verdict_text':
          appendLog(`[Verdict Output] ${data.text}`);
          break;
          
        case 'error':
          appendLog(`❌ Error during execution: ${data.message}`, 'log-error');
          badgePulse.className = 'status-pulse blocked';
          badgeText.innerText = 'EVALUATION ERROR';
          btnRun.disabled = false;
          eventSource.close();
          break;
          
        case 'done':
          appendLog('> Evaluation sequence finished.', 'log-system');
          mcpStatus.style.display = 'none';
          btnRun.disabled = false;
          eventSource.close();
          break;
      }
    } catch (err) {
      appendLog(`[System Error] Failed processing event: ${err.message}`, 'log-error');
    }
  };
  
  eventSource.onerror = (err) => {
    appendLog('❌ SSE Connection interrupted.', 'log-error');
    badgePulse.className = 'status-pulse blocked';
    badgeText.innerText = 'CONNECTION LOST';
    btnRun.disabled = false;
    if (eventSource) eventSource.close();
  };
});

function jsonParseOrNull(str) {
  try {
    return JSON.parse(str);
  } catch (e) {
    return null;
  }
}

// Render the parsed verdict card
function renderVerdict(verdict) {
  currentVerdict = verdict;
  
  // Transition views
  verdictPlaceholder.style.display = 'none';
  verdictDetails.style.display = 'flex';
  
  // Render badge & classes
  verdictTextBadge.innerText = verdict.decision.replace('_', ' ');
  verdictConfidence.innerText = (verdict.confidence * 100).toFixed(0) + '%';
  verdictRationale.innerText = verdict.rationale;
  
  // Update styling based on decision
  verdictCard.className = 'verdict-header-card';
  badgePulse.className = 'status-pulse';
  
  if (verdict.decision === 'BLOCK_CHANGE') {
    verdictCard.classList.add('blocked');
    verdictTextBadge.className = 'verdict-badge blocked';
    badgePulse.classList.add('blocked');
    badgeText.innerText = 'RELEASE BLOCKED';
  } else {
    verdictCard.classList.add('approved');
    verdictTextBadge.className = 'verdict-badge approved';
    badgePulse.classList.add('approved');
    badgeText.innerText = 'RELEASE APPROVED';
  }
  
  // Render risks
  verdictRisks.innerHTML = '';
  if (verdict.risks && verdict.risks.length > 0) {
    verdict.risks.forEach(risk => {
      const div = document.createElement('div');
      div.className = 'risk-item';
      div.innerText = risk;
      verdictRisks.appendChild(div);
    });
  } else {
    verdictRisks.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; font-style: italic;">No critical risks identified.</div>';
  }
  
  appendLog(`✨ Root Agent produced verdict: ${verdict.decision} with ${verdict.confidence * 100}% confidence. Subjecting decision to Gated Checkpoint.`, 'log-system');
}

// Human Gate controls handling
btnGateAgree.addEventListener('click', () => {
  if (!currentVerdict) return;
  
  btnGateAgree.className = 'btn btn-primary';
  btnGateOverride.className = 'btn btn-secondary';
  overrideFormGroup.style.display = 'none';
  
  chosenDecision = currentVerdict.decision;
  overrideNotes.value = `Agreement with automated release gate analysis: ${currentVerdict.rationale}`;
  btnSubmitGate.disabled = false;
  btnSubmitGate.innerText = 'Confirm & Record Audit Trace';
});

btnGateOverride.addEventListener('click', () => {
  if (!currentVerdict) return;
  
  btnGateOverride.className = 'btn btn-primary';
  btnGateAgree.className = 'btn btn-secondary';
  overrideFormGroup.style.display = 'flex';
  overrideNotes.focus();
  
  // Propose the opposite decision
  chosenDecision = (currentVerdict.decision === 'BLOCK_CHANGE') ? 'APPROVE_CHANGE' : 'BLOCK_CHANGE';
  overrideNotes.value = `Overriding automated verdict (${currentVerdict.decision}) because: `;
  btnSubmitGate.disabled = false;
  btnSubmitGate.innerText = 'Confirm & Override (Audit Trace)';
});

// Submit decision and trigger idempotent write-back
btnSubmitGate.addEventListener('click', async () => {
  if (!chosenDecision || !currentVerdict) return;
  
  btnSubmitGate.disabled = true;
  btnSubmitGate.innerText = '⚙️ Writing Audit Trace to Phoenix...';
  
  try {
    const response = await fetch('/approve-gate', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        decision: chosenDecision,
        override_notes: overrideNotes.value,
        rationale: currentVerdict.rationale,
        risks: currentVerdict.risks
      })
    });
    
    if (!response.ok) {
      const errText = await response.text();
      throw new Error(errText || 'Network write failure');
    }
    
    const result = await response.json();
    
    // Display Modal Success with Debug Info
    successMessage.innerText = `Decision registered successfully! Your manual approval has been audited under prompt template "${result.prompt_name}" on Arize Phoenix Cloud.`;
    auditDebugDetails.innerHTML = `<strong>Version ID:</strong> ${result.prompt_version_id}<br><strong>Audit Log:</strong><br>${JSON.stringify(result.audit_record, null, 2)}`;
    modalSuccess.style.display = 'flex';
    
    // Update badge status based on the final decision
    badgePulse.className = 'status-pulse ' + (chosenDecision === 'BLOCK_CHANGE' ? 'blocked' : 'approved');
    badgeText.innerText = chosenDecision === 'BLOCK_CHANGE' ? 'MANUALLY BLOCKED' : 'MANUALLY APPROVED';
    
  } catch (error) {
    alert(`Audit write-back failed: ${error.message}`);
    btnSubmitGate.disabled = false;
    btnSubmitGate.innerText = 'Confirm & Record Audit Trace';
  }
});

btnCloseModal.addEventListener('click', () => {
  modalSuccess.style.display = 'none';
});
