// Copies chords from the first verse / chorus into later stanzas that have none.
// Positions are approximate: a chord keeps its relative position (in syllables) within the line.
// Works on the song.json block format: a line is a list of segments, a segment is "text" or [chord, text].

const VOWELS = "aeiouyáéíóúůýěäöüàèìòùâêîôûåæøœ";
const isVowel = (ch) => VOWELS.includes(ch.toLowerCase());
const isLetter = (ch) => /\p{L}/u.test(ch ?? "");

const hasChord = (line) => line.some((seg) => typeof seg !== "string");
const lineText = (line) => line.map((seg) => (typeof seg === "string" ? seg : seg[1])).join("");
const isChordOnly = (line) => hasChord(line) && !/\p{L}/u.test(lineText(line));

// Notes such as "2x", "(mezihra)", "Ref.:" are not sung lines: they get no chords and don't count.
const ANNOTATION = /^\s*(?:[(\[].*[)\]]\s*$|\d+\s*[x×]|(?:ref|rec|mezihra|předehra|dohra|sólo|solo)\b)/iu;
const isLyric = (line) => !isChordOnly(line) && syllables(lineText(line)).length >= 2 && !ANNOTATION.test(lineText(line));

/** Start offsets of the syllables in a plain text line (Czech-ish heuristics, good enough for English). */
function syllables(text) {
  const out = [];
  for (const m of text.matchAll(/\p{L}+(?:['’]\p{L}+)*/gu)) {
    const word = m[0], base = m.index;
    const nuclei = [];
    for (let i = 0; i < word.length; i++) {
      if (isVowel(word[i]) && (i === 0 || !isVowel(word[i - 1]))) nuclei.push(i);
    }
    if (!nuclei.length) {
      // syllabic r/l ("vlk", "krk", "trh"); one-letter prepositions (v, k, s, z) have no syllable
      if (word.length > 1 && /[rl]/i.test(word)) out.push(base);
      continue;
    }
    out.push(base); // the first syllable starts with the word
    for (let k = 1; k < nuclei.length; k++) {
      // the consonant right before a vowel belongs to its syllable ("ces-tou", "ša-ty"); "ch" is one sound
      let start = nuclei[k];
      if (start > 0 && !isVowel(word[start - 1])) start -= 1;
      if (word.slice(start - 1, start + 1).toLowerCase() === "ch") start -= 1;
      out.push(base + start);
    }
  }
  return out;
}

/** Template line -> { chords: [{chord, at}] } where `at` is the relative position 0..1 (1 = end of line). */
function analyse(line) {
  let text = "";
  const marks = [];
  for (const seg of line) {
    if (typeof seg === "string") { text += seg; continue; }
    marks.push({ chord: seg[0], offset: text.length });
    text += seg[1];
  }
  const syl = syllables(text);
  if (!syl.length) return null;
  return marks.map(({ chord, offset }) => {
    // index of the syllable the chord sits on = number of syllables that start before it,
    // minus one when the chord sits inside a word (in the middle of a syllable: "ce[G]sta")
    let k = 0;
    while (k < syl.length && syl[k] < offset) k++;
    if (k > 0 && (k === syl.length || syl[k] !== offset) && isLetter(text[offset - 1]) && isLetter(text[offset])) k--;
    return { chord, at: k / syl.length };
  });
}

/** Puts the template chords onto a plain text line. */
function place(text, chords) {
  const syl = syllables(text);
  if (!syl.length || !chords.length) return [text];
  const n = syl.length;
  const slots = []; // { idx (0..n, n = end of line), chord }
  for (const { chord, at } of chords) {
    let idx = Math.min(n, Math.round(at * n));
    if (at < 1 && idx === n) idx = n - 1;
    const prev = slots[slots.length - 1];
    if (prev && idx <= prev.idx) {
      if (prev.idx + 1 <= n && (prev.idx + 1 < n || at === 1)) idx = prev.idx + 1;
      else { prev.chord += " " + chord; continue; } // no room left: share the syllable
    }
    slots.push({ idx, chord });
  }
  const line = [];
  const first = slots[0].idx < n ? syl[slots[0].idx] : text.length;
  if (first > 0) line.push(text.slice(0, first));
  slots.forEach((s, i) => {
    const from = s.idx < n ? syl[s.idx] : text.length;
    const next = slots[i + 1];
    const to = next ? (next.idx < n ? syl[next.idx] : text.length) : text.length;
    line.push([s.chord, text.slice(from, to)]);
  });
  return line;
}

const FILLABLE = new Set(["verse", "chorus"]);

/** A block split into stanzas at empty lines; a stanza = text lines (chord-only lines are left out). */
function stanzas(block) {
  const out = [[]];
  for (const line of block.lines) {
    if (!line.length) { if (out[out.length - 1].length) out.push([]); continue; }
    if (isLyric(line)) out[out.length - 1].push(line);
  }
  return out.filter((s) => s.length);
}

/**
 * Template per block type: the first stanza where at least half of the lines have chords,
 * otherwise the stanza with the most chorded lines.
 * -> { all: [analysis | null per line], chorded: [analysis of chorded lines] }
 */
function templates(blocks) {
  const best = {};
  for (const b of blocks) {
    if (!FILLABLE.has(b.type)) continue;
    for (const st of stanzas(b)) {
      const n = st.filter(hasChord).length;
      if (!n) continue;
      const good = n * 2 >= st.length;
      const cur = best[b.type];
      if (!cur || (!cur.good && (good || n > cur.n))) best[b.type] = { st, n, good };
    }
  }
  const out = {};
  for (const [type, { st }] of Object.entries(best)) {
    const all = st.map((l) => (hasChord(l) ? analyse(l) : null));
    const chorded = all.filter((a) => a && a.length);
    if (chorded.length) out[type] = { all, chorded };
  }
  return out;
}

const pick = (tpl, j) => tpl.all[j] || tpl.chorded[j % tpl.chorded.length];

/** Can anything be filled in? (used to show / hide the toggle) */
export function canFill(song) {
  const tpl = templates(song.blocks);
  return song.blocks.some((b) => tpl[b.type] && stanzas(b).some((st) => st.some((l) => !hasChord(l))));
}

/**
 * Returns blocks where text lines without chords (in verses / choruses) get chords from the
 * matching line of the template stanza. Filled lines are marked with `line.filled = true`.
 */
export function fillChords(blocks) {
  const tpl = templates(blocks);
  return blocks.map((b) => {
    const t = tpl[b.type];
    if (!t) return b;
    let j = 0; // index of the text line within the current stanza
    let changed = false;
    const lines = b.lines.map((line) => {
      if (!line.length) { j = 0; return line; }
      if (!isLyric(line)) return line;
      const k = j++;
      if (hasChord(line)) return line;
      const out = place(lineText(line), pick(t, k));
      if (out.length === 1 && typeof out[0] === "string") return line;
      out.filled = true;
      changed = true;
      return out;
    });
    return changed ? { ...b, lines } : b;
  });
}
