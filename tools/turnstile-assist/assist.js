// CertIFIED assist: behaves like the human clicking "I am human".
// Cloudflare renders its checkbox inside nested iframes; a plain page
// script cannot see it, but an extension content script with
// all_frames + challenges.cloudflare.com matches can.
(() => {
  const CLICK_ROUNDS = 40;          // ~2 minutes of patience
  const INTERVAL_MS = 1500;
  let rounds = 0;

  const tryClick = () => {
    let clicked = false;
    const candidates = document.querySelectorAll(
      "input[type='checkbox'], .cb-c, .cb-i, label");
    for (const el of candidates) {
      const r = el.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) continue;   // invisible filler
      try {
        el.click();
        clicked = true;
      } catch (e) { /* keep looking */ }
    }
    return clicked;
  };

  const tick = () => {
    rounds += 1;
    tryClick();
    if (rounds < CLICK_ROUNDS) {
      setTimeout(tick, INTERVAL_MS);
    }
  };

  // only worth clicking while a challenge is on screen
  const body = (document.body && document.body.innerText) || "";
  if (/verify you are human|security verification|verifying|just a moment/i
      .test(body) || document.querySelector("iframe[src*='challenges']")) {
    setTimeout(tick, 800);
  } else {
    // re-check once the widget iframe shows up late
    const obs = new MutationObserver(() => {
      if (document.querySelector("iframe[src*='challenges'], "
          + "input[type='checkbox']")) {
        obs.disconnect();
        setTimeout(tick, 800);
      }
    });
    obs.observe(document.documentElement, {childList: true, subtree: true});
    setTimeout(() => obs.disconnect(), 60000);
  }
})();
