// Deterministic scene validator: rejects forbidden APIs before render (supports canvas & three_d scenes).
const FORBIDDEN = [
  /Math\.random/, /requestAnimationFrame/, /setTimeout|setInterval/, /\bDate\b/, /performance\./,
  /\bwindow\b/, /\bdocument\b/, /\bfetch\b/, /XMLHttpRequest|WebSocket/, /\bimport\b|\brequire\b/,
  /new\s+Image|Image\(/, /\beval\b|new\s+Function/, /\bprocess\b|\bglobalThis\b/, /ctx\.filter/,
  /\bBuffer\b/, /child_process/, /__proto__|constructor\s*\(/
];
function validateScene(code) {
  const problems = [];
  for (const re of FORBIDDEN) if (re.test(code)) problems.push('forbidden: ' + re);
  try { new Function('return (' + code.replace(/^\s*\/\/.*$/gm, '').trim() + ')'); }
  catch (e) { problems.push('syntax: ' + e.message); }
  return problems;
}
module.exports = { validateScene };
