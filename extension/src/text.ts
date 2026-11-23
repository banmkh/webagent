// String cuts must never split a UTF-16 surrogate pair: a lone half (e.g. of 📱) is not valid
// Unicode, the server's JSON parser rejects the whole request (422) and the user saw "could not
// reach the server". Lengths stay in UTF-16 units, so every existing cap still holds.
export function cut(s: string, start: number, end: number): string {
  const splits = (i: number): boolean =>
    i > 0 && i < s.length && /[\uD800-\uDBFF]/.test(s[i - 1]) && /[\uDC00-\uDFFF]/.test(s[i])
  let a = Math.max(0, start)
  let b = Math.min(s.length, end)
  if (splits(a)) a += 1 // would start on a low half: skip it
  if (splits(b)) b -= 1 // would end after a high half: drop it
  return b > a ? s.slice(a, b) : ''
}
