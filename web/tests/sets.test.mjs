import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BLANK_SET, pickSet, setsWon } from '../lib/sets.js';
import { tr } from '../lib/i18n.js';

const play = (picks, max) => picks.reduce((sets, [index, meWon]) => pickSet(sets, index, meWon, max), [BLANK_SET]);

test('picking set winners keeps the sheet a legal best-of-five', () => {
  let sets = play([[0, true], [1, false], [2, true]], 5);
  assert.equal(sets.length, 4, 'two sets to one: one empty set left to tap');
  sets = pickSet(sets, 3, true, 5);
  assert.deepEqual([setsWon(sets, true), setsWon(sets, false), sets.length], [3, 1, 4], 'decided: no empty set');
  // changing the lost set to a win decides the match a set earlier; the fourth set has to go
  sets = pickSet(sets, 1, true, 5);
  assert.deepEqual([setsWon(sets, true), sets.length], [3, 3]);
  // tapping the same player again clears that set and reopens the match
  sets = pickSet(sets, 0, true, 5);
  assert.deepEqual([setsWon(sets, true), sets.length], [2, 3]);
  assert.deepEqual(pickSet([BLANK_SET], 0, false, 3).length, 2);
});

test('Czech strings keep one-letter words on the same line as the next word', () => {
  assert.equal(tr('cs', 'toast_disputed'), 'Zápas rozporován a zrušen');
  assert.equal(tr('en', 'toast_disputed').includes(' '), false);
});
