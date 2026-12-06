// site/interconnect.js — interconnector capacity AVAILABLE now, from Elexon REMIT outage notices.
//
// The live twin of engine/remit.py (aios-harness#319): the import dial divides net imports by the
// capacity the cable operators declare available, not the full rated capacity of a cable that is
// partly or wholly out. Same reading of a notice as the engine: the latest revision of each notice,
// dismissed notices ignored, a profile step overrides the headline figure, a missing or negative
// figure is skipped, and a cable is never counted above its rated capacity. No DOM; the network is
// an injectable httpGet so it is unit-tested under node (interconnect.test.mjs).

const ELEXON = 'https://data.elexon.co.uk/bmrs/api/v1';

const valid = (c) => typeof c === 'number' && Number.isFinite(c) && c >= 0;

function latestRevisions(notices) {
  const best = new Map();
  for (const n of notices) {
    const b = best.get(n.mrid);
    if (!b || n.revisionNumber > b.revisionNumber) best.set(n.mrid, n);
  }
  return [...best.values()];
}

// The capacity one raw REMIT message declares at instant t (ms), or null if it does not cover t.
function capacityAt(n, t) {
  for (const p of n.outageProfile || []) {
    if (Date.parse(p.startTime) <= t && t < Date.parse(p.endTime)) return valid(p.capacity) ? p.capacity : null;
  }
  const end = n.eventEndTime ? Date.parse(n.eventEndTime) : Infinity;
  if (Date.parse(n.eventStartTime) <= t && t < end) return valid(n.availableCapacity) ? n.availableCapacity : null;
  return null;
}

// Σ over the cables in `links` ({code: {capacity_mw, remit_asset}}) of the MW available at isoTime.
export function availableMw(notices, links, isoTime) {
  const t = Date.parse(isoTime);
  const live = latestRevisions(notices).filter((n) => n.eventStatus !== 'Dismissed');
  let total = 0;
  for (const link of Object.values(links)) {
    let mw = link.capacity_mw;
    for (const n of live) {
      if (n.assetId !== link.remit_asset) continue;
      const c = capacityAt(n, t);
      if (c !== null) mw = Math.min(mw, c);
    }
    total += mw;
  }
  return total;
}

const pad = (n) => String(n).padStart(2, '0');
const isoMinZ = (d) =>
  `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}` +
  `T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}Z`;

// Read the notices covering now for every cable (Elexon's list takes one asset per call), then
// their details in one call, and return {mw, at}. Throws if any call fails: the caller falls back.
export async function fetchAvailable(links, nowMs, httpGet) {
  const from = isoMinZ(new Date(nowMs - 60 * 60 * 1000));
  const to = isoMinZ(new Date(nowMs + 60 * 60 * 1000));
  const lists = await Promise.all(Object.values(links).map((l) => httpGet(
    `${ELEXON}/remit/list/by-event?from=${from}&to=${to}&assetId=${encodeURIComponent(l.remit_asset)}` +
    '&latestRevisionOnly=true&format=json')));
  const ids = [...new Set(lists.flatMap((r) => (r.data || []).map((m) => m.id)))];
  let notices = [];
  if (ids.length) {
    const detail = await httpGet(`${ELEXON}/remit?${ids.map((i) => `messageId=${i}`).join('&')}&format=json`);
    notices = detail.data || [];
  }
  const at = new Date(nowMs).toISOString();
  return { mw: availableMw(notices, links, at), at };
}

// The capacity the import dial divides by: the live REMIT figure, else the build-time figure in
// import_power.json, else the rated fleet. Returns {mw, basis} so the page can say which.
export function importCapacity(live, ipData) {
  if (live && live.mw > 0) return { mw: live.mw, basis: 'live' };
  const b = ipData && ipData.available_mw;
  if (b && b.mw > 0) return { mw: b.mw, basis: 'build' };
  return { mw: (ipData && ipData.capacity_mw) || 10300, basis: 'rated' };
}
