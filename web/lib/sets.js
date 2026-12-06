// The result sheet's set list, kept apart from the component so it can be checked on its own.
// A set is { reporter_points, opponent_points }; the reporter is the player filling in the sheet.

export const BLANK_SET = { reporter_points: '', opponent_points: '' };
export const setFilled = (s) => s.reporter_points !== '' && s.opponent_points !== '';
// Sets won by me (the reporter) or by the opponent among the filled ones.
export const setsWon = (sets, byMe) => sets.filter((s) => setFilled(s) && (byMe ? Number(s.reporter_points) > Number(s.opponent_points) : Number(s.opponent_points) > Number(s.reporter_points))).length;

// Tapping who took set `index` in a best-of-`max` match. Tapping the same player again clears the
// set. The list that comes back is always a legal sheet: nothing after the set that decided the
// match, and exactly one empty set to tap while the match is still open.
export function pickSet(sets, index, meWon, max) {
  const needed = Math.ceil(max / 2);
  const again = setsWon([sets[index]], meWon) === 1;
  // A quick pick records 11:7; the exact points can be typed in instead.
  const picked = meWon ? { reporter_points: 11, opponent_points: 7 } : { reporter_points: 7, opponent_points: 11 };
  const out = [];
  for (const set of sets.map((s, i) => (i === index ? (again ? BLANK_SET : picked) : s)).filter(setFilled)) {
    if (Math.max(setsWon(out, true), setsWon(out, false)) === needed) break;
    out.push(set);
  }
  return Math.max(setsWon(out, true), setsWon(out, false)) < needed ? [...out, BLANK_SET] : out;
}
