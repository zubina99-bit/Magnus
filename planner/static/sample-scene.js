(function (root) {
  'use strict';
  // Pure, reversible scene maths shared by the browser page and tests.
  var IMAGE = { width: 1536, height: 1024 };
  // Top face of the photographed notebook, clockwise from upper left, in image pixels.
  var COVER = [[158, 420], [741, 336], [1044, 643], [314, 770]];
  var SHEET = { width: 600, height: 450 };
  function clamp(v) { return Math.max(0, Math.min(1, v)); }
  function ease(t) { return t < .5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2; }
  function pose(progress) {
    var p = clamp(progress);
    var shiftEnd = 6 + ease(clamp((p - .72) / .1));
    var studyStart = 6 + ease(clamp((p - .84) / .08));
    return {
      progress: p,
      zoom: 1 + .04 * ease(clamp(p / .25)),
      trace: ease(clamp(p / .15)),
      rules: clamp((p - .12) / .13),
      paper: clamp((p - .25) / .12),
      lift: ease(clamp((p - .25) / .4)),
      content: clamp((p - .38) / .2),
      shiftEnd: shiftEnd,
      studyStart: studyStart,
      studyEnd: studyStart + 1,
      overlap: shiftEnd - studyStart > .02,
      caption: clamp((p - .92) / .05),
      finished: p >= .97
    };
  }
  function lerpQuad(a, b, t) {
    return a.map(function (pt, i) { return [pt[0] + (b[i][0] - pt[0]) * t, pt[1] + (b[i][1] - pt[1]) * t]; });
  }
  // CSS matrix3d that maps a w×h box (origin top-left) onto the quad.
  function homography(w, h, q) {
    var x0 = q[0][0], y0 = q[0][1], x1 = q[1][0], y1 = q[1][1], x2 = q[2][0], y2 = q[2][1], x3 = q[3][0], y3 = q[3][1];
    var dx1 = x1 - x2, dx2 = x3 - x2, dy1 = y1 - y2, dy2 = y3 - y2;
    var sx = x0 - x1 + x2 - x3, sy = y0 - y1 + y2 - y3;
    var den = dx1 * dy2 - dx2 * dy1;
    var g = (sx * dy2 - dx2 * sy) / den, hh = (dx1 * sy - sx * dy1) / den;
    var a = x1 - x0 + g * x1, b = x3 - x0 + hh * x3, d = y1 - y0 + g * y1, e = y3 - y0 + hh * y3;
    a /= w; d /= w; g /= w; b /= h; e /= h; hh /= h;
    return [a, d, 0, g, b, e, 0, hh, 0, 0, 1, 0, x0, y0, 0, 1];
  }
  function project(m, x, y) {
    var w = m[3] * x + m[7] * y + m[15];
    return [(m[0] * x + m[4] * y + m[12]) / w, (m[1] * x + m[5] * y + m[13]) / w];
  }
  // Same cover-crop for the photograph and every overlay; zoom is about the notebook centre.
  function camera(boxW, boxH, focusX, focusY, zoom) {
    var base = Math.max(boxW / IMAGE.width, boxH / IMAGE.height);
    var ox = (boxW - IMAGE.width * base) * focusX, oy = (boxH - IMAGE.height * base) * focusY;
    var cx = 600, cy = 555, s = base * zoom;
    return { scale: s, x: ox + base * cx - s * cx, y: oy + base * cy - s * cy };
  }
  root.WorkStudyScene = { IMAGE: IMAGE, COVER: COVER, SHEET: SHEET, pose: pose, lerpQuad: lerpQuad, homography: homography, project: project, camera: camera };
})(typeof window === 'undefined' ? globalThis : window);
