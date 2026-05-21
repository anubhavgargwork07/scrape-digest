const form = document.querySelector("#searchForm");
const queryInput = document.querySelector("#query");
const results = document.querySelector("#results");
const notes = document.querySelector("#notes");
const statusPill = document.querySelector("#statusPill");
const brandTitle = document.querySelector("#brandTitle");
const brandTagline = document.querySelector("#brandTagline");
const themeToggle = document.querySelector("#themeToggle");
const startCompare = document.querySelector("#startCompare");

const taglines = [
  "Smart Price Compare",
  "Find Better Deals",
  "Shop With Confidence",
];

let taglineIndex = 0;

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("theme", theme);

  if (!themeToggle) {
    return;
  }

  const isDark = theme === "dark";
  themeToggle.textContent = isDark ? "Bright Mode" : "Dark Mode";
  themeToggle.setAttribute("aria-label", isDark ? "Switch to bright mode" : "Switch to dark mode");
}

function animateBrandTitle() {
  if (!brandTitle) {
    return;
  }

  const shift = Math.sin(Date.now() / 650) * 8;
  brandTitle.style.setProperty("--title-shift", `${shift}px`);
  requestAnimationFrame(animateBrandTitle);
}

function rotateBrandTagline() {
  if (!brandTagline) {
    return;
  }

  brandTagline.classList.add("is-changing");

  setTimeout(() => {
    taglineIndex = (taglineIndex + 1) % taglines.length;
    brandTagline.textContent = taglines[taglineIndex];
    brandTagline.classList.remove("is-changing");
  }, 220);
}

setTheme(localStorage.getItem("theme") || "light");
animateBrandTitle();
setInterval(rotateBrandTagline, 2400);

themeToggle?.addEventListener("click", () => {
  const currentTheme = document.documentElement.dataset.theme || "light";
  setTheme(currentTheme === "dark" ? "light" : "dark");
});

startCompare?.addEventListener("click", () => {
  queryInput.focus();
  queryInput.scrollIntoView({ behavior: "smooth", block: "center" });
});

function rupees(value) {
  if (typeof value !== "number") {
    return "Price unavailable";
  }

  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value);
}

function escapeHtml(value) {
  return String(value || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function proxiedImageUrl(url) {
  if (url.startsWith("/")) {
    return url;
  }

  return `/api/image?url=${encodeURIComponent(url)}`;
}

function setLoading(isLoading) {
  const submitButton = form?.querySelector("button");
  if (submitButton) {
    submitButton.disabled = isLoading;
  }

  if (statusPill) {
    statusPill.textContent = isLoading ? "Searching" : "Ready";
  }
}

function renderEmpty(message) {
  results.innerHTML = `<div class="empty-state">${message}</div>`;
}

function renderResults(items) {
  if (!items.length) {
    renderEmpty("No matching products were found. Try a more exact product name.");
    return;
  }

  results.innerHTML = items
    .map((item) => {
      const badge = item.best ? '<span class="best-badge">Best price</span>' : "";
      const rating = item.rating ? `<div class="rating">${escapeHtml(item.rating)}</div>` : '<div class="rating">Rating unavailable</div>';
      const image = item.imageUrl
        ? `<a class="product-image-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer" aria-label="Open ${escapeHtml(item.store)} listing">
            <img class="product-image" src="${escapeHtml(proxiedImageUrl(item.imageUrl))}" alt="${escapeHtml(item.title)}" loading="lazy" onerror="this.closest('.product-media').innerHTML='<div class=&quot;product-image placeholder&quot;>Image unavailable</div>'">
          </a>`
        : '<div class="product-image placeholder" aria-label="Product image unavailable">No image</div>';
      let saving = "No saving";
      if (typeof item.saving === "number" && item.saving > 0) {
        saving = `Save ${rupees(item.saving)}`;
      } else if (item.best) {
        saving = "Lowest price";
      }

      return `
        <article class="result-card">
          <div class="product-media">
            ${image}
          </div>
          ${item.store === "Flipkart" ? `<a class="product-link-under-image" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.url)}</a>` : ""}
          <div class="store-row">
            <div class="store-name">${escapeHtml(item.store)}</div>
            ${badge}
          </div>
          <div class="product-title">${escapeHtml(item.title)}</div>
          <div class="price">${rupees(item.price)}</div>
          <div class="saving-row">
            <span>Saving</span>
            <strong>${escapeHtml(saving)}</strong>
          </div>
          ${rating}
          <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">Open listing</a>
        </article>
      `;
    })
    .join("");
}

function renderNotes(errors) {
  if (!errors.length) {
    notes.hidden = true;
    notes.textContent = "";
    return;
  }

  notes.hidden = false;
  notes.innerHTML = errors.map((error) => `<div>${escapeHtml(error)}</div>`).join("");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const query = queryInput.value.trim();
  if (!query) {
    renderEmpty("Enter a product name first.");
    return;
  }

  setLoading(true);
  renderEmpty("Fetching prices from Amazon and Flipkart...");
  renderNotes([]);

  try {
    const response = await fetch(`/api/compare?q=${encodeURIComponent(query)}`);
    const payload = await response.json();

    if (!response.ok) {
      throw new Error(payload.error || "Search failed.");
    }

    renderResults(payload.results);
    renderNotes(payload.errors);
  } catch (error) {
    renderEmpty(error.message);
  } finally {
    setLoading(false);
  }
});
