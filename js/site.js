/* ============================================================
   画面の動き（ふだんは編集しません）

   ページの中身は build.py が HTML として作っています。
   このファイルは、次の「動き」だけを担当します。
   ・ダーク／ライトの切り替えボタン
   ・言語の切り替え（日本語ページ ⇔ 英語ページ）と、選んだ言語の記憶
   ・ブラウザの言語とページの言語が違う人への案内
   ・NOTES の「すべて／お知らせ／使い方」の絞り込み
   ・前の形式のURL（?lang=en）から、英語ページへの移動
   外部のサービスやスクリプトは、一切使っていません。
   ============================================================ */
(function () {
  "use strict";

  var LANGS = ["ja", "en"];
  var body = document.body;
  var pageLang = body.getAttribute("data-lang") === "en" ? "en" : "ja";

  function getStored(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function setStored(key, val) {
    try { localStorage.setItem(key, val); } catch (e) { /* 保存できなくても続けます */ }
  }

  // もう一方の言語のページのURL（ヘッダーの言語リンクから取る）
  var switchLink = document.querySelector(".controls .lang-switch");
  function otherUrl() { return switchLink ? switchLink.href : null; }

  /* ---------- 前の形式のURL（?lang=en / ?lang=ja） ---------- */
  var q = null;
  try { q = new URLSearchParams(location.search).get("lang"); } catch (e) { q = null; }
  if (LANGS.indexOf(q) >= 0) {
    setStored("rw-lang", q);
    if (q !== pageLang && otherUrl()) {
      location.replace(otherUrl() + location.hash);
      return;
    }
  }

  /* ---------- 言語の切り替え ---------- */
  Array.prototype.forEach.call(document.querySelectorAll(".lang-switch"), function (a) {
    a.addEventListener("click", function () {
      var l = a.getAttribute("data-lang");
      if (LANGS.indexOf(l) >= 0) { setStored("rw-lang", l); }
      if (location.hash) { a.href = a.href.split("#")[0] + location.hash; }
    });
  });

  /* ---------- ブラウザの言語が違う人への案内 ---------- */
  function browserLang() {
    var list = [];
    try {
      if (navigator.languages && navigator.languages.length) { list = Array.prototype.slice.call(navigator.languages); }
      else if (navigator.language) { list = [navigator.language]; }
    } catch (e) { list = []; }
    for (var i = 0; i < list.length; i++) {
      var code = String(list[i] || "").toLowerCase().split("-")[0];
      if (LANGS.indexOf(code) >= 0) { return code; }
    }
    return list.length ? "en" : null;
  }
  var hint = document.getElementById("lang-hint");
  var stored = getStored("rw-lang");
  var b = browserLang();
  if (hint && LANGS.indexOf(stored) < 0 && b && b !== pageLang) {
    hint.hidden = false;
  }

  /* ---------- ダーク／ライト ---------- */
  var themeBtn = document.getElementById("theme-btn");
  function currentTheme() {
    var t = document.documentElement.getAttribute("data-theme");
    if (t === "dark" || t === "light") { return t; }
    return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
  }
  function themeText() {
    themeBtn.textContent = currentTheme() === "dark"
      ? themeBtn.getAttribute("data-to-light")
      : themeBtn.getAttribute("data-to-dark");
  }
  if (themeBtn) {
    themeBtn.hidden = false;
    themeText();
    themeBtn.addEventListener("click", function () {
      var next = currentTheme() === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      setStored("rw-theme", next);
      themeText();
    });
  }

  /* ---------- NOTES の絞り込み ---------- */
  var chipBox = document.querySelector(".chips");
  if (chipBox) {
    var notes = document.querySelectorAll(".notes-list .note");
    var empty = document.querySelector(".notes-list .empty");
    chipBox.hidden = false;
    Array.prototype.forEach.call(chipBox.querySelectorAll(".chip"), function (chip) {
      chip.addEventListener("click", function () {
        var f = chip.getAttribute("data-filter");
        var shown = 0;
        Array.prototype.forEach.call(chipBox.querySelectorAll(".chip"), function (c) {
          c.setAttribute("aria-pressed", c === chip ? "true" : "false");
        });
        Array.prototype.forEach.call(notes, function (n) {
          var ok = f === "all" || n.getAttribute("data-category") === f;
          n.hidden = !ok;
          if (ok) { shown++; }
        });
        if (empty) { empty.hidden = shown > 0; }
      });
    });
  }
})();
