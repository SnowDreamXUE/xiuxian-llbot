document.documentElement.classList.add("js-ready");

const sidebar = document.getElementById("sidebar");
const menuButton = document.querySelector(".menu-button");

if (sidebar && menuButton) {
  function setMenu(open) {
    sidebar.classList.toggle("open", open);
    menuButton.setAttribute("aria-expanded", String(open));
    menuButton.setAttribute("aria-label", open ? "收起导航" : "展开导航");
  }

  menuButton.addEventListener("click", () => setMenu(!sidebar.classList.contains("open")));
  document.addEventListener("click", event => {
    if (sidebar.classList.contains("open") &&
        !sidebar.contains(event.target) && !menuButton.contains(event.target)) {
      setMenu(false);
    }
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && sidebar.classList.contains("open")) {
      setMenu(false);
      menuButton.focus();
    }
  });
}

const stopDialog = document.getElementById("stop-dialog");
let stopForm;

document.addEventListener("submit", event => {
  const form = event.target;
  if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
    event.preventDefault();
  }
  if (form.hasAttribute("data-stop-form") && stopDialog?.showModal) {
    event.preventDefault();
    stopForm = form;
    stopDialog.returnValue = "";
    stopDialog.showModal();
  }
});

stopDialog?.addEventListener("close", () => {
  if (stopDialog.returnValue === "stop") stopForm.submit();
});

const liveView = document.querySelector("[data-live-view]");
if (liveView) {
  const refreshTime = document.querySelector("[data-refresh-time]");
  const refreshLink = document.querySelector("[data-refresh-trigger]");
  const fragmentUrl = new URL(window.location.pathname, window.location.origin);
  fragmentUrl.searchParams.set("fragment", "true");
  const timeFormat = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", second: "2-digit",
    hourCycle: "h23"
  });
  let eventFilter = "all";
  let refreshing = false;

  function showRefreshTime() {
    if (!refreshTime) return;
    const now = new Date();
    refreshTime.hidden = false;
    refreshTime.dateTime = now.toISOString();
    refreshTime.textContent = `更新于 ${timeFormat.format(now)}`;
  }

  function showEvents() {
    for (const button of liveView.querySelectorAll("[data-event-filter]")) {
      button.setAttribute("aria-pressed", String(button.dataset.eventFilter === eventFilter));
    }
    const events = liveView.querySelector("[data-events-list]");
    const errors = liveView.querySelector("[data-errors-list]");
    if (events) events.hidden = eventFilter === "error";
    if (errors) errors.hidden = eventFilter !== "error";
  }

  async function refresh(manual = false) {
    if (refreshing || stopDialog?.open || (!manual && document.hidden)) return;
    refreshing = true;
    try {
      const response = await fetch(fragmentUrl, { cache: "no-store", redirect: "error" });
      if (!response.ok) throw new Error("刷新失败");
      const fragment = new DOMParser().parseFromString(await response.text(), "text/html");
      if (stopDialog?.open) return;

      const incoming = new Map(
        [...fragment.querySelectorAll("[data-refresh-region]")].map(region => [region.dataset.refreshRegion, region])
      );
      if (!incoming.size) throw new Error("刷新内容为空");
      let updated = false;
      for (const region of liveView.querySelectorAll("[data-refresh-region]")) {
        const active = document.activeElement;
        const focusedFilter = region.contains(active) && active.dataset.eventFilter;
        const focusedSummary = region.contains(active) && active.matches(".connection-detail summary");
        if (region.contains(active) && !focusedFilter && !focusedSummary) continue;
        const replacement = incoming.get(region.dataset.refreshRegion);
        if (!replacement) continue;
        const details = replacement.querySelector(".connection-detail");
        if (details) details.open = Boolean(region.querySelector(".connection-detail[open]"));
        region.replaceWith(replacement);
        if (focusedFilter) replacement.querySelector(`[data-event-filter="${focusedFilter}"]`).focus({ preventScroll: true });
        if (focusedSummary) replacement.querySelector(".connection-detail summary").focus({ preventScroll: true });
        updated = true;
      }
      showEvents();
      if (updated) showRefreshTime();
    } catch {
      if (manual) window.location.assign(refreshLink.href);
    } finally {
      refreshing = false;
    }
  }

  liveView.addEventListener("click", event => {
    const button = event.target.closest("[data-event-filter]");
    if (!button) return;
    eventFilter = button.dataset.eventFilter;
    showEvents();
  });
  refreshLink?.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    event.preventDefault();
    refresh(true);
  });
  showEvents();
  showRefreshTime();
  setInterval(refresh, Number(liveView.dataset.pollSeconds) * 1000);
}

for (const form of document.querySelectorAll("form[data-addrow]")) {
  const body = form.querySelector("tbody");
  const addButton = form.querySelector("[data-add]");
  const blankRow = body.lastElementChild.cloneNode(true);

  function renumberRows() {
    [...body.rows].forEach((row, index) => {
      const number = row.querySelector("[data-row-number]");
      const enabled = row.querySelector("[data-enabled-index]");
      if (number) number.textContent = String(index + 1);
      if (enabled) enabled.value = String(index);
    });
  }

  addButton.addEventListener("click", () => {
    const row = blankRow.cloneNode(true);
    body.append(row);
    renumberRows();
    row.querySelector("input").focus();
  });
  body.addEventListener("click", event => {
    const button = event.target.closest("[data-remove]");
    if (!button) return;
    const row = button.closest("tr");
    const nextButton = (row.nextElementSibling || row.previousElementSibling)?.querySelector("[data-remove]");
    row.remove();
    renumberRows();
    (nextButton || addButton).focus();
  });
}
