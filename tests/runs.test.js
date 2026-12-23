const test = require('node:test');
const assert = require('node:assert');
const findRuns = require('../seatfinder/static/runs.js');

const S = (row, str) => [...str].map((c, i) => ({ row, pos: i + 1, free: c === 'o' }));

test('finds run of exactly n', () =>
  assert.deepEqual(findRuns(S('C', 'xxooooxx'), 4), [{ row: 'C', start: 3, end: 6, length: 4 }]));
test('longer run reported whole', () =>
  assert.equal(findRuns(S('E', 'xoooooox'), 4)[0].length, 6));
test('short runs ignored', () => assert.deepEqual(findRuns(S('B', 'xoooxooox'), 4), []));
test('runs do not cross rows', () =>
  assert.deepEqual(findRuns([...S('A', 'xxoo'), ...S('B', 'ooxx')], 4), []));
test('aisle gap breaks run', () =>
  assert.deepEqual(
    findRuns(
      [1, 2, 4, 5].map((pos) => ({ row: 'A', pos, free: true })),
      4
    ),
    []
  ));
test('unsorted input', () => assert.equal(findRuns(S('A', 'oooo').reverse(), 4).length, 1));
test('n=1', () => assert.equal(findRuns(S('A', 'oxo'), 1).length, 2));
test('two runs in one row', () =>
  assert.deepEqual(findRuns(S('A', 'ooooxoooo'), 4), [
    { row: 'A', start: 1, end: 4, length: 4 },
    { row: 'A', start: 6, end: 9, length: 4 },
  ]));
test('run at end of row', () =>
  assert.deepEqual(findRuns(S('A', 'xxoooo'), 4), [{ row: 'A', start: 3, end: 6, length: 4 }]));
test('empty and bad input', () => {
  assert.deepEqual(findRuns([], 4), []);
  assert.deepEqual(findRuns(S('A', 'oooo'), 0), []);
});
test('duplicate position does not break a run', () =>
  assert.deepEqual(
    findRuns([1, 2, 3, 3, 4].map((pos) => ({ row: 'A', pos, free: true })), 4),
    [{ row: 'A', start: 1, end: 4, length: 4 }]
  ));
test('duplicate position with one taken counts as taken', () =>
  assert.deepEqual(
    findRuns(
      [{ row: 'A', pos: 1, free: true }, { row: 'A', pos: 2, free: true }, { row: 'A', pos: 2, free: false },
       { row: 'A', pos: 3, free: true }, { row: 'A', pos: 4, free: true }],
      4
    ),
    []
  ));
