const $ = (selector) => document.querySelector(selector);
const form = $('#upload-form');
let jobId = null;
let osmd = null;
let chart = null;
let cursor = null;
let lastBar = -1;

function setSensitivityInput(range, output) {
  range.addEventListener('input', () => output.textContent = Number(range.value).toFixed(2).replace(/0$/, '') + '×');
}
setSensitivityInput($('[name=sensitivity]'), $('#sensitivity-out'));
setSensitivityInput($('#rq-sensitivity'), $('#rq-out'));

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const data = new FormData(form);
  if (!String(data.get('bpm') || '').trim()) data.delete('bpm');
  $('#status').classList.remove('hidden');
  $('#result').classList.add('hidden');
  $('#status-label').textContent = 'Uploading';
  $('#status-progress').textContent = 'Sending audio…';
  document.querySelectorAll('.steps span').forEach((item) => item.className = '');
  try {
    const response = await fetch('/api/jobs', { method: 'POST', body: data });
    if (!response.ok) {
      const payload = await response.json();
      const detail = Array.isArray(payload.detail)
        ? payload.detail.map((item) => item.msg || item).join(', ')
        : (payload.detail || 'Upload failed');
      throw new Error(detail);
    }
    const job = await response.json();
    jobId = job.id;
    poll(job.id);
  } catch (error) {
    $('#status-label').textContent = 'Error';
    $('#status-progress').textContent = error.message;
  }
});

async function poll(id) {
  const response = await fetch(`/api/jobs/${id}`);
  const job = await response.json();
  updateStatus(job);
  if (job.stage === 'done') {
    showResult(job);
    return;
  }
  if (job.stage === 'error') return;
  setTimeout(() => poll(id), 1000);
}

function updateStatus(job) {
  const order = ['separate', 'transcribe', 'engrave', 'done'];
  const index = order.indexOf(job.stage);
  $('#status-label').textContent = job.stage === 'queued' ? 'Queued' : job.stage[0].toUpperCase() + job.stage.slice(1);
  $('#status-progress').textContent = job.progress;
  document.querySelectorAll('.steps span').forEach((item) => {
    const itemIndex = order.indexOf(item.dataset.stage);
    item.className = itemIndex < index ? 'done' : itemIndex === index ? 'active' : '';
  });
}

async function showResult(job) {
  $('#status').classList.add('hidden');
  $('#result').classList.remove('hidden');
  $('#score-title').textContent = job.title || 'Drums';
  $('#original').src = job.files.original;
  $('#drums').src = job.files.drums;
  $('#download-xml').href = job.files.musicxml;
  $('#download-midi').href = job.files.midi;
  $('#download-wav').href = job.files.drums;
  chart = job.chart;
  $('#bpm').textContent = Math.round(chart.bpm);
  $('#bars').textContent = chart.bar_starts.length;

  const xmlResponse = await fetch(job.files.musicxml);
  const xml = await xmlResponse.text();
  if (!osmd) osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay('osmd', { autoResize: true, drawTitle: false, drawSubtitle: false });
  await osmd.load(xml);
  osmd.render();
  if (typeof osmd.cursor !== 'undefined') {
    cursor = osmd.cursor;
    cursor.show();
  }
  setupAudioCursor();
}

function setupAudioCursor() {
  const original = $('#original');
  original.ontimeupdate = () => {
    if (!chart || !chart.bar_starts) return;
    let bar = 0;
    for (let i = 0; i < chart.bar_starts.length; i++) {
      if (chart.bar_starts[i] <= original.currentTime) bar = i;
      else break;
    }
    if (bar !== lastBar) {
      lastBar = bar;
      $('#current-bar').textContent = `${bar + 1} of ${chart.bar_starts.length}`;
      if (cursor) {
        try {
          cursor.reset();
          for (let i = 0; i < bar; i++) {
            for (let step = 0; step < 16; step++) cursor.next();
          }
          cursor.show();
        } catch (_) {}
      }
    }
  };
}

$('#requantize').addEventListener('click', async () => {
  if (!jobId) return;
  const data = new FormData();
  data.set('sensitivity', $('#rq-sensitivity').value);
  const bpm = $('#rq-bpm').value;
  if (bpm) data.set('bpm', bpm);
  data.set('rotation', $('#rq-rotation').value);
  $('#requantize').disabled = true;
  const response = await fetch(`/api/jobs/${jobId}/requantize`, { method: 'POST', body: data });
  $('#requantize').disabled = false;
  if (!response.ok) throw new Error((await response.json()).detail || 'Re-quantize failed');
  showResult(await response.json());
});

$('#print').addEventListener('click', () => window.print());
