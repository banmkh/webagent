// Fixed page used to pin the widget's v1 snapshot payload (deep:false, redact:false).
export const GOLDEN_PAGE = `
  <header><a href="/shop.html#/cart">Cart (2)</a><a href="https://other.example/x?ref=abc">Partner</a></header>
  <main>
    <h1>Blue shirt</h1>
    <button type="button" data-sku="BS-1">Add Blue shirt to cart</button>
    <form method="post" action="/order?step=2">
      <label for="n">Full name</label><input id="n" name="fullname" />
      <input type="email" name="email" placeholder="you@example.com" />
      <input type="password" name="pw" aria-label="Password" />
      <select name="size" aria-label="Size"><option value="">Choose</option><option value="m">M</option></select>
      <textarea name="note" aria-label="Note"></textarea>
      <button type="submit">Đặt hàng</button>
    </form>
    <a href="#section-2">Jump</a>
    <div role="button" aria-label="Help token=abcd1234efgh5678ijkl9012mnop">?</div>
  </main>`
