/* Shell behaviour only: the mobile menu and the reader's theme choice.
   No analytics, no third-party scripts, no network requests. */
(function () {
  "use strict";
  var root = document.documentElement;
  var STORAGE_KEY = "uutistenlukija-theme";
  var DARK_QUERY = "(prefers-color-scheme: dark)";

  function storedTheme() {
    try {
      var value = window.localStorage.getItem(STORAGE_KEY);
      return value === "dark" || value === "light" ? value : null;
    } catch (error) {
      return null;
    }
  }

  function systemTheme() {
    return window.matchMedia && window.matchMedia(DARK_QUERY).matches ? "dark" : "light";
  }

  /* Resolve before any interaction: an explicit choice wins, otherwise the OS
     preference applies, so the theme tokens and the ported sheet agree on first
     paint instead of half-switching. */
  var theme = storedTheme() || systemTheme();
  root.setAttribute("data-theme", theme);
  root.style.colorScheme = theme;

  var themeToggles = [
    document.getElementById("theme-toggle"),
    document.getElementById("theme-toggle-menu"),
  ].filter(function (button) { return button; });

  function syncThemeControls(value) {
    themeToggles.forEach(function (button) {
      button.setAttribute("aria-pressed", value === "dark" ? "true" : "false");
      button.setAttribute("aria-label", "Tumma teema");
    });
  }

  syncThemeControls(theme);
  themeToggles.forEach(function (button) {
    button.addEventListener("click", function () {
      var current = root.getAttribute("data-theme") || systemTheme();
      var next = current === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      root.style.colorScheme = next;
      syncThemeControls(next);
      try {
        window.localStorage.setItem(STORAGE_KEY, next);
      } catch (error) {
        /* Storage unavailable: the choice still applies for this page view. */
      }
    });
  });

  var menuButton = document.getElementById("hamburger");
  var nav = document.getElementById("main-nav-menu");
  var menuClose = document.getElementById("menu-close");
  if (menuButton && nav) {
    var setOpen = function (open) {
      nav.classList.toggle("nav-open", open);
      menuButton.setAttribute("aria-expanded", open ? "true" : "false");
      menuButton.setAttribute("aria-label", open ? "Sulje valikko" : "Avaa valikko");
      root.setAttribute("data-menu-open", open ? "true" : "false");
      if (open && nav.closest) {
        root.style.setProperty("--menu-top", nav.closest("header").getBoundingClientRect().bottom + "px");
      }
    };
    menuButton.addEventListener("click", function () {
      var opening = !nav.classList.contains("nav-open");
      setOpen(opening);
      if (opening && menuClose) menuClose.focus();
    });
    if (menuClose) menuClose.addEventListener("click", function () {
      setOpen(false);
      menuButton.focus();
    });
    document.addEventListener("click", function (event) {
      var consent = document.getElementById("consent-dialog");
      if (consent && (consent.open || consent.contains(event.target))) return;
      if (nav.classList.contains("nav-open") && !nav.contains(event.target) && !menuButton.contains(event.target)) setOpen(false);
    });
    document.addEventListener("keydown", function (event) {
      var consent = document.getElementById("consent-dialog");
      if (!nav.classList.contains("nav-open") || (consent && consent.open)) return;
      if (event.key === "Escape") {
        setOpen(false);
        menuButton.focus();
        event.preventDefault && event.preventDefault();
      } else if (event.key === "Tab") {
        var controls = Array.prototype.slice.call(nav.querySelectorAll(".menu-directory a[href], .menu-directory button"));
        var first = controls[0], last = controls[controls.length - 1];
        if (event.shiftKey && (document.activeElement === first || document.activeElement === menuButton)) {
          event.preventDefault(); last.focus();
        } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === menuButton)) {
          event.preventDefault(); first.focus();
        }
      }
    });
  }

  var search = document.getElementById("header-search");
  var searchToggle = document.getElementById("header-search-toggle");
  var searchInput = document.getElementById("header-search-input");
  if (search && searchToggle && searchInput) {
    var setSearchOpen = function (open, focusInput) {
      search.classList.toggle("site-search--collapsed", !open);
      searchToggle.setAttribute("aria-expanded", open ? "true" : "false");
      searchToggle.setAttribute("aria-label", open ? "Sulje haku" : "Avaa haku");
      if (open && focusInput) searchInput.focus();
    };
    setSearchOpen(!search.classList.contains("site-search--collapsed"), false);
    searchToggle.addEventListener("click", function () {
      setSearchOpen(search.classList.contains("site-search--collapsed"), true);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      var consent = document.getElementById("consent-dialog");
      if (consent && consent.open) return;
      if (!search.classList.contains("site-search--collapsed")) {
        setSearchOpen(false, false);
        searchToggle.focus();
      }
    });
  }
})();

/* Page-local reader actions and resilient image failure states. */
(function () {
  "use strict";
  var images = document.querySelectorAll ? document.querySelectorAll("img[data-image-fallback]") : [];
  Array.prototype.forEach.call(images, function (image) {
    function imageError() {
      // A cached home page can outlive a rendition. Retry the exact reviewed
      // src once, including failures that occurred before this deferred script.
      if (image.hasAttribute("srcset")) {
        image.removeAttribute("srcset");
        image.removeAttribute("sizes");
        return;
      }
      if (image.dataset.fallbackApplied === "true") return;
      image.dataset.fallbackApplied = "true";
      var surface = image.closest("figure, .portal-lead__image, .portal-feed-item__thumb, .portal-teaser__thumb, .portal-row-card__thumb, .related-story__thumb");
      if (surface) surface.classList.add("image-unavailable");
      image.hidden = true;
      if (image.dataset.imageFallback === "hero" && surface && !surface.querySelector(".image-unavailable__message")) {
        var caption = surface.querySelector(".article-hero-caption");
        if (caption) caption.hidden = true;
        var message = document.createElement("p");
        message.className = "image-unavailable__message";
        message.textContent = "Kuva ei ole saatavilla.";
        surface.insertBefore(message, surface.firstChild);
      }
    }
    image.addEventListener("error", imageError);
    if (image.complete && !image.naturalWidth && image.hasAttribute("srcset")) imageError();
  });

  function legacyCopy(value) {
    if (!document.createElement || !document.body) return false;
    var field = document.createElement("textarea");
    field.value = value;
    field.setAttribute("readonly", "");
    field.style.position = "fixed";
    field.style.opacity = "0";
    document.body.appendChild(field);
    field.select();
    var copied = false;
    try { copied = document.execCommand("copy"); } catch (error) { copied = false; }
    document.body.removeChild(field);
    return copied;
  }

  var rssButtons = document.querySelectorAll ? document.querySelectorAll("[data-rss-copy-url]") : [];
  Array.prototype.forEach.call(rssButtons, function (button) {
    button.hidden = false;
    button.addEventListener("click", async function () {
      var url = button.getAttribute("data-rss-copy-url");
      var feedback = document.getElementById(button.getAttribute("aria-describedby"));
      try {
        if (window.navigator && window.navigator.clipboard && window.isSecureContext) {
          await window.navigator.clipboard.writeText(url);
        } else if (!legacyCopy(url)) {
          throw new Error("copy unavailable");
        }
        if (feedback) feedback.textContent = "Syötteen osoite kopioitu. Lisää se RSS-lukijaasi.";
      } catch (error) {
        if (feedback) feedback.textContent = "Kopiointi ei onnistunut. Valitse ja kopioi yllä näkyvä syötteen osoite RSS-lukijaasi.";
      }
    });
  });

  var shareButtons = document.querySelectorAll ? document.querySelectorAll("[data-share-url]") : [];
  Array.prototype.forEach.call(shareButtons, function (button) {
    button.addEventListener("click", async function () {
      var url = button.getAttribute("data-share-url");
      var feedback = document.getElementById(button.getAttribute("aria-describedby"));
      try {
        if (window.navigator && typeof window.navigator.share === "function") {
          try {
            await window.navigator.share({ title: document.title, url: url });
            if (feedback) feedback.textContent = "Jakaminen avattiin.";
            return;
          } catch (error) {
            if (error && error.name === "AbortError") return;
          }
        }
        if (window.navigator && window.navigator.clipboard && window.isSecureContext) {
          await window.navigator.clipboard.writeText(url);
        } else if (!legacyCopy(url)) {
          throw new Error("copy unavailable");
        }
        if (feedback) feedback.textContent = "Linkki kopioitu.";
      } catch (error) {
        if (error && error.name === "AbortError") return;
        if (feedback) feedback.textContent = "Linkin kopiointi ei onnistunut.";
      }
    });
  });
})();

/* Explicit, keyboard-friendly fragment navigation. The links work without JS. */
(function () {
  'use strict';
  var picker = document.getElementById('guide-picker');
  var town = document.getElementById('guide-town');
  var go = document.getElementById('guide-go');
  if (!picker || !town || !go) return;
  go.addEventListener('click', function () {
    var target = document.getElementById(town.value);
    if (!target) return;
    var details = target.closest ? target.closest('details') : null;
    if (details) details.open = true;
    window.location.hash = target.id;
    target.setAttribute('tabindex', '-1');
    target.focus({preventScroll: true});
    target.scrollIntoView({block: 'start'});
  });
  picker.hidden = false;
})();

/* Personalize the quiet homepage Oma kunta shortcut from the reader's own localStorage choice. */
(function () {
  "use strict";
  var link = document.getElementById("rail-oma-kunta");
  if (!link || !window.localStorage) return;
  try {
    var raw = window.localStorage.getItem("uutistenlukija_oma_kunta");
    if (!raw) return;
    var slug = "";
    var name = "";
    if (raw.charAt(0) === "{") {
      var parsed = JSON.parse(raw);
      if (parsed && typeof parsed.slug === "string") slug = parsed.slug;
      if (parsed && typeof parsed.name === "string") name = parsed.name.trim();
    } else {
      slug = String(raw).trim().toLowerCase();
      name = slug ? slug.charAt(0).toUpperCase() + slug.slice(1) : "";
    }
    if (!/^[a-z0-9-]+$/.test(slug) || !name || name.length > 60) return;
    link.setAttribute("href", "/oma-kunta/#" + slug);
    link.textContent = "Oma kunta: " + name;
  } catch (error) {
    /* Storage unavailable: keep the static link unchanged. */
  }
})();

/* Reveal collapsed guide sections when arriving through their direct links. */
(function () {
  if (!window.location || !window.addEventListener) return;
  function revealTown() {
    var id;
    try { id = decodeURIComponent(window.location.hash.slice(1)); } catch (_) { return; }
    var target = document.getElementById(id);
    if (!target || !target.closest) return;
    if (!target.closest('.guide-page')) return;
    var details = target.closest ? target.closest('details') : null;
    if (details) { details.open = true; target.scrollIntoView({block: 'start'}); }
  }
  window.addEventListener('hashchange', revealTown);
  revealTown();
})();
