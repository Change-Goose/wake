'use strict';
/* QR-Scanner per Browser-Kamera. Nutzt BarcodeDetector, sonst jsQR (static/jsQR.js, Apache-2.0). */
window.WakeScan = {
  async start(video, onResult, onFail) {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({video: {facingMode: 'environment'}});
    } catch (e) { onFail(e); return () => {}; }
    video.srcObject = stream;
    try { await video.play(); } catch (e) { /* Autoplay-Regeln: Nutzer hat ja geklickt */ }
    let det = null;
    if ('BarcodeDetector' in window) { try { det = new BarcodeDetector({formats: ['qr_code']}); } catch (e) { det = null; } }
    if (!det && !window.jsQR) {
      await new Promise((res, rej) => { const s = document.createElement('script'); s.src = '/static/jsQR.js'; s.onload = res; s.onerror = rej; document.head.append(s); })
        .catch(() => { stream.getTracks().forEach(x => x.stop()); onFail(new Error('jsQR')); });
      if (!window.jsQR) return () => {};
    }
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d', {willReadFrequently: true});
    let stopped = false;
    const stop = () => { stopped = true; stream.getTracks().forEach(x => x.stop()); video.srcObject = null; };
    const tick = async () => {
      if (stopped) return;
      if (video.readyState >= 2 && video.videoWidth) {
        try {
          let text = null;
          if (det) { const r = await det.detect(video); if (r.length) text = r[0].rawValue; }
          else {
            canvas.width = video.videoWidth; canvas.height = video.videoHeight;
            ctx.drawImage(video, 0, 0);
            const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
            const c = window.jsQR(img.data, img.width, img.height);
            if (c) text = c.data;
          }
          if (text) { stop(); onResult(text); return; }
        } catch (e) { /* nächster Frame */ }
      }
      setTimeout(tick, 150);
    };
    tick();
    return stop;
  },
};
