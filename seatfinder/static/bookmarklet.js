// Row checker. Runs on a Cinemark seat map page the user has opened themselves.
// Reads the seats already on the page; makes no network requests.
//
// Seat map markup (read 2026-12-22):
//   .seatRow > .seatBlock[info="ROW,SEATNUM,PHYSROW,COL[,SHOWTIMEID]"]
//   real seat:  <button available="True|False" seattype="seat|wheelchair|companion">
//   aisle gap:  <input class="seatBlank">
// COL is the grid column, so an aisle shows up as a missing column.
// N and findRuns are supplied by the wrapper the server adds around this file.
var BANNER_ID = 'seatfinder-banner';
var HIT = 'data-seatfinder-hit';

var old = document.querySelectorAll('[' + HIT + ']');
for (var i = 0; i < old.length; i++) {
  old[i].style.outline = '';
  old[i].style.outlineOffset = '';
  old[i].removeAttribute(HIT);
}
var oldBanner = document.getElementById(BANNER_ID);
if (oldBanner) oldBanner.remove();

var seats = [];
var byKey = {};
var blocks = document.querySelectorAll('.seatRow .seatBlock[info]');
for (var j = 0; j < blocks.length; j++) {
  var el = blocks[j];
  if (el.tagName !== 'BUTTON') continue;
  var p = (el.getAttribute('info') || '').split(',');
  var col = parseInt(p[3], 10);
  if (p.length < 4 || isNaN(col)) continue;
  var rowKey = p[2] + '|' + p[0];
  var free = el.getAttribute('available') === 'True' && el.getAttribute('seattype') === 'seat';
  seats.push({ row: rowKey, pos: col, free: free });
  if (!byKey[rowKey + '|' + col]) byKey[rowKey + '|' + col] = [];
  byKey[rowKey + '|' + col].push({ el: el, letter: p[0], num: parseInt(p[1], 10) });
}

var message;
if (!seats.length) {
  message = 'Open a Cinemark seat map first.';
} else {
  var runs = findRuns(seats, N);
  var parts = [];
  var rowsHit = {};
  for (var r = 0; r < runs.length; r++) {
    var run = runs[r];
    var nums = [];
    for (var c = run.start; c <= run.end; c++) {
      var cell = byKey[run.row + '|' + c];
      for (var d = 0; d < cell.length; d++) {
        cell[d].el.style.outline = '3px solid #FF9F1C';
        cell[d].el.style.outlineOffset = '1px';
        cell[d].el.setAttribute(HIT, '1');
        if (!isNaN(cell[d].num)) nums.push(cell[d].num);
      }
    }
    var letter = byKey[run.row + '|' + run.start][0].letter;
    rowsHit[run.row] = true;
    var lo = Math.min.apply(null, nums);
    var hi = Math.max.apply(null, nums);
    parts.push('row ' + letter + ' (seats ' + lo + '\u2013' + hi + ')');
  }
  var count = Object.keys(rowsHit).length;
  message = count
    ? count + (count === 1 ? ' row fits ' : ' rows fit ') + N + ' together: ' + parts.join(', ')
    : 'No row has ' + N + ' seats together.';
}

var banner = document.createElement('div');
banner.id = BANNER_ID;
banner.setAttribute('role', 'status');
banner.textContent = message + '  ';
banner.style.cssText =
  'position:fixed;top:0;left:0;right:0;z-index:2147483647;background:#04342C;color:#E1F5EE;' +
  'font:15px/1.4 system-ui,sans-serif;padding:10px 16px;text-align:center';
var x = document.createElement('button');
x.textContent = 'Close';
x.style.cssText =
  'margin-left:12px;background:transparent;color:inherit;border:1px solid currentColor;' +
  'border-radius:6px;padding:2px 10px;font:inherit;cursor:pointer';
x.onclick = function () {
  banner.remove();
};
banner.appendChild(x);
document.body.appendChild(banner);
