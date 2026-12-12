"""Identify the rendered certificate on a trusted issuer record."""

from __future__ import annotations

import re
from urllib.parse import urlsplit


CERTIFICATE_PATH = re.compile(r"/certificates/[a-z0-9_-]+/?", re.IGNORECASE)


def is_issuer_record(url: str, issuer: str) -> bool:
    page = urlsplit(url)
    trusted = urlsplit(issuer)
    return (
        (page.scheme, page.netloc) == (trusted.scheme, trusted.netloc)
        and CERTIFICATE_PATH.fullmatch(page.path) is not None
    )


VERIFIED_ARTWORK = r"""
({ issuer, recipient }) => {
  const record = location.pathname.match(/^\/certificates\/([a-z0-9_-]+)\/?$/i);
  if (location.origin !== issuer || !record || !document.body) return null;

  const normalize = value => value.normalize('NFKC').replace(/\s+/gu, ' ').trim().toLowerCase();
  const matchesRecord = root => {
    const text = normalize(root.innerText || '');
    const student = text.match(/\b(?:student|recipient)\s*:\s*(.+?)(?=\s+\b(?:school|course|certificate\s+id|issued|expires)\s*:|$)/u)
      || text.match(/presented to\s+(.+?)(?=\s+(?:for|organised|organized)\b|$)/u);
    const course = /\bcourse\s*:\s*(?:the\s+)?youth\s+empowered\s+program(?:me)?(?=\s+\b(?:certificate\s+id|issued|expires)\s*:|$)/u
      .test(text)
      || /\byouth empowered program(?:me)?\b/u.test(text);
    const ids = [...text.matchAll(/\bcertificate\s+id\s*:\s*([a-z0-9_-]+)/gu)];
    return student && student[1] === normalize(recipient) && course
      && ids.some(match => match[1] === record[1].toLowerCase());
  };
  const root = [...document.querySelectorAll('main, [role="main"]'), document.body]
    .find(matchesRecord);
  if (!root) return null;

  const area = element => {
    const box = element.getBoundingClientRect();
    const ratio = box.width / box.height;
    if (box.width < 360 || box.height < 215 || ratio < 0.8 || ratio > 2.2) return 0;
    const style = getComputedStyle(element);
    if (style.visibility !== 'visible' || style.opacity === '0' || !element.getClientRects().length) return 0;
    return box.width * box.height;
  };
  const title = /\bcertificate of (?:completion|participation|achievement)\b/u;
  const artwork = [...root.querySelectorAll('div, article, section, figure')]
    .filter(element => {
      if (!area(element)) return false;
      const text = normalize(element.innerText || '');
      const certificateText = title.test(text) || /\b(?:this certificate is presented to|this is to certify)\b/u.test(text);
      return certificateText && text.includes(normalize(recipient))
        && /\byouth empowered program(?:me)?\b/u.test(text);
    });
  if (artwork.length) return artwork.sort((a, b) => area(a) - area(b))[0];

  const media = [...root.querySelectorAll('img, canvas, svg')]
    .filter(element => {
      if (!area(element) || element.closest('header, nav, footer')) return false;
      if (element instanceof HTMLImageElement) return element.complete && element.naturalWidth > 0;
      if (element instanceof HTMLCanvasElement) return element.width > 0 && element.height > 0;
      return true;
    });
  const labeled = media.filter(element => {
    if (['alt', 'title', 'aria-label', 'id', 'class'].some(attribute =>
      /certificat/i.test(element.getAttribute(attribute) || ''))) return true;
    if (!(element instanceof HTMLImageElement) || !element.currentSrc) return false;
    const source = new URL(element.currentSrc);
    return source.protocol === 'https:'
      && source.pathname.toLowerCase().split(/[/.]/).includes(record[1].toLowerCase());
  });
  if (labeled.length === 1) return labeled[0];
  return null;
}
"""
