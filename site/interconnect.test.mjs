import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { availableMw, fetchAvailable, importCapacity } from './interconnect.js';

// The same real Elexon REMIT messages the engine tests use (tests/test_remit.py), so the live dial and
// the settled heatmap read a notice the same way.
const fix = (n) => JSON.parse(readFileSync(new URL(`../tests/fixtures/remit/${n}.json`, import.meta.url))).data[0];
const WORKS = fix('ifa_construction_rev3');   // IFA works: headline 1500, profile 1000 to 1 Dec 16:53
const TRIP = fix('ifa_cooling_rev4');         // IFA trip 17 Nov 23:16 - 18 Nov 01:09, 0 MW
const LINKS = {
  INTFR: { capacity_mw: 2000, remit_asset: 'I_IEG-FRAN1' },
  INTNED: { capacity_mw: 1000, remit_asset: 'I_IBG-BRTN1' },
};

test('availableMw — profile step overrides the headline; other cables count in full', () => {
  assert.equal(availableMw([WORKS], LINKS, '2026-11-15T12:00:00Z'), 1000 + 1000);
  assert.equal(availableMw([WORKS], LINKS, '2026-12-05T12:00:00Z'), 1500 + 1000);
  assert.equal(availableMw([WORKS], LINKS, '2026-10-01T12:00:00Z'), 2000 + 1000);
});

test('availableMw — overlapping notices take the lowest; the trip ends', () => {
  assert.equal(availableMw([WORKS, TRIP], LINKS, '2026-11-18T00:00:00Z'), 0 + 1000);
  assert.equal(availableMw([WORKS, TRIP], LINKS, '2026-11-18T02:00:00Z'), 1000 + 1000);
});

test('availableMw — latest revision only; dismissed ignored; odd figures skipped; never above rated', () => {
  const at = '2026-11-18T00:00:00Z';
  const r1 = { ...TRIP, revisionNumber: 1, availableCapacity: 500 };
  const r9 = { ...TRIP, revisionNumber: 9, availableCapacity: 1200 };
  assert.equal(availableMw([r9, r1], LINKS, at), 1200 + 1000);
  assert.equal(availableMw([r1, r9], LINKS, at), 1200 + 1000);
  assert.equal(availableMw([{ ...TRIP, eventStatus: 'Dismissed' }], LINKS, at), 3000);
  assert.equal(availableMw([{ ...TRIP, availableCapacity: null }], LINKS, at), 3000);
  assert.equal(availableMw([{ ...TRIP, availableCapacity: -5 }], LINKS, at), 3000);
  assert.equal(availableMw([{ ...TRIP, availableCapacity: 2500 }], LINKS, at), 3000);
});

test('fetchAvailable — one list call per cable, one detail call, then the available total', async () => {
  const asked = [];
  const httpGet = async (url) => {
    asked.push(url);
    if (url.includes('/remit/list/by-event')) {
      return { data: url.includes('assetId=I_IEG-FRAN1') ? [{ id: 933367 }, { id: 936781 }] : [] };
    }
    assert.ok(url.includes('messageId=933367') && url.includes('messageId=936781'));
    return { data: [TRIP, WORKS] };
  };
  const now = Date.parse('2026-11-18T00:00:00Z');
  const r = await fetchAvailable(LINKS, now, httpGet);
  assert.equal(r.mw, 1000);                         // IFA tripped to 0, BritNed full
  assert.equal(asked.filter((u) => u.includes('/list/by-event')).length, 2);
  assert.ok(asked.every((u) => !u.includes('/list/') || u.includes('latestRevisionOnly=true')));
});

test('fetchAvailable — no notices at all means no detail call and full capacity', async () => {
  const asked = [];
  const r = await fetchAvailable(LINKS, Date.parse('2026-10-01T12:00:00Z'),
    async (url) => { asked.push(url); return { data: [] }; });
  assert.equal(r.mw, 3000);
  assert.equal(asked.length, 2);
});

test('importCapacity — live REMIT first, then the build-time figure, then the rated fleet', () => {
  const ip = { capacity_mw: 10300, available_mw: { at: '2026-12-06T12:00:00Z', mw: 8289 } };
  assert.deepEqual(importCapacity({ mw: 8000 }, ip), { mw: 8000, basis: 'live' });
  assert.deepEqual(importCapacity(null, ip), { mw: 8289, basis: 'build' });
  assert.deepEqual(importCapacity(null, { capacity_mw: 10300 }), { mw: 10300, basis: 'rated' });
  assert.deepEqual(importCapacity({ mw: 0 }, ip), { mw: 8289, basis: 'build' });   // 0 is not usable
});
