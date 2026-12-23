// Finds runs of adjacent free seats within one row.
// seats: [{row, pos, free}] in any order. pos is the seat's grid position;
// a missing position (an aisle) breaks a run.
// Returns [{row, start, end, length}] for every maximal run with length >= n.
function findRuns(seats, n) {
  var out = [];
  if (!seats || !(n >= 1)) return out;
  var rows = {};
  var order = [];
  for (var i = 0; i < seats.length; i++) {
    var s = seats[i];
    if (!rows[s.row]) {
      rows[s.row] = [];
      order.push(s.row);
    }
    rows[s.row].push(s);
  }
  for (var r = 0; r < order.length; r++) {
    var row = rows[order[r]].slice().sort(function (a, b) {
      return a.pos - b.pos;
    });
    var start = null;
    var prev = null;
    var close = function () {
      if (start !== null && prev - start + 1 >= n) {
        out.push({ row: order[r], start: start, end: prev, length: prev - start + 1 });
      }
      start = null;
    };
    // Several seats at one position count as one cell, free only if all are free.
    var cells = [];
    for (var c = 0; c < row.length; c++) {
      var last = cells[cells.length - 1];
      if (last && last.pos === row[c].pos) last.free = last.free && !!row[c].free;
      else cells.push({ pos: row[c].pos, free: !!row[c].free });
    }
    for (var k = 0; k < cells.length; k++) {
      var seat = cells[k];
      if (start !== null && (!seat.free || seat.pos !== prev + 1)) close();
      if (seat.free) {
        if (start === null) start = seat.pos;
        prev = seat.pos;
      }
    }
    close();
  }
  return out;
}
if (typeof module !== 'undefined' && module.exports) module.exports = findRuns;
