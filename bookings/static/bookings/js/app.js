/* GymBook: динамическое поведение страниц без перезагрузки (ЛЗ 9 и ЛЗ 11).
 *
 * Принцип «прогрессивного улучшения»: все формы работают и без JavaScript (обычный POST и
 * редирект). Если скрипт загрузился, формы с атрибутом data-ajax отправляются через fetch,
 * сервер отвечает JSON, а скрипт точечно обновляет нужное место страницы.
 *
 *   data-ajax="book | cancel | status | cart-add"  - отправить форму через fetch
 *   data-confirm="Текст вопроса"                    - спросить подтверждение перед отправкой
 *   data-counter                                    - показывать счётчик оставшихся символов
 *   data-live-search                                - «живой поиск» (форма на странице поиска)
 */
(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);

  // ---------- уведомления (вместо перезагрузки страницы ради сообщения) ----------
  function toast(text, level) {
    let box = $("#toasts");
    if (!box) {
      box = document.createElement("div");
      box.id = "toasts";
      box.setAttribute("role", "status");
      box.setAttribute("aria-live", "polite");
      document.body.appendChild(box);
    }
    const item = document.createElement("div");
    item.className = "toast " + (level || "info");
    item.textContent = text; // textContent, а не innerHTML: текст никогда не станет разметкой (XSS)
    box.appendChild(item);
    setTimeout(() => item.remove(), 4500);
  }

  function badge(text, cssClass) {
    const span = document.createElement("span");
    span.className = "badge " + cssClass;
    span.textContent = text;
    return span;
  }

  // ---------- отправка формы через fetch ----------
  async function postForm(form, body) {
    const response = await fetch(form.action, {
      method: "POST",
      body: body, // уже содержит скрытое поле csrfmiddlewaretoken: CSRF-защита работает как обычно
      headers: { "X-Requested-With": "fetch", Accept: "application/json" },
      credentials: "same-origin",
    });
    const type = response.headers.get("content-type") || "";
    if (!type.includes("application/json")) {
      if (response.redirected) { window.location.href = response.url; } // например, нужно войти
      throw new Error("Сервер вернул не JSON (" + response.status + ")");
    }
    return response.json();
  }

  // ---------- что менять на странице после ответа сервера ----------
  function setCartCount(count) {
    const holder = $("#cart-count");
    if (holder) holder.textContent = count ? " (" + count + ")" : "";
  }

  const handlers = {
    // запись на занятие: обновить число мест и вид карточки
    book(form, data) {
      const card = form.closest("[data-slot]");
      if (!card || !data.slot) return;
      const free = $(".js-free", card);
      if (free) free.textContent = "Свободно мест: " + data.slot.free + " из " + data.slot.capacity;
      const actions = $(".js-actions", card);
      if (!actions) return;
      if (data.ok || data.level === "warning") {
        actions.replaceChildren(badge("Вы записаны", "b-info"));
      } else if (data.slot.free === 0) {
        actions.replaceChildren(badge("Мест нет", "b-rejected"));
      }
    },

    // «Выбрать»: кнопка превращается в метку, счётчик в меню обновляется
    "cart-add"(form, data) {
      if (data.ok) form.replaceWith(badge("Выбрано", "b-info"));
      if (typeof data.cart_count === "number") setCartCount(data.cart_count);
    },

    // отмена брони пользователем
    cancel(form, data) {
      if (!data.booking) return;
      const row = form.closest("tr");
      const status = row && $(".js-status", row);
      if (status) {
        status.textContent = data.booking.label;
        status.className = "badge js-status b-" + data.booking.status;
      }
      if (data.ok) form.remove();
    },

    // подтверждение/отклонение заявки администратором
    status(form, data) {
      if (!data.ok || !data.booking) return;
      const row = form.closest("tr");
      if (form.hasAttribute("data-remove-row")) { // на обзоре решённая заявка пропадает из списка
        if (row) row.remove();
        return;
      }
      const status = row && $(".js-status", row);
      if (status) {
        status.textContent = data.booking.label;
        status.className = "badge js-status b-" + data.booking.status;
      }
      form.querySelectorAll("button[name=status]").forEach((button) => {
        button.hidden = button.value === data.booking.status; // уже выбранное действие прячем
      });
    },
  };

  document.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;

    const question = form.dataset.confirm;
    if (question && !window.confirm(question)) {
      event.preventDefault();
      return;
    }
    const kind = form.dataset.ajax;
    if (!kind || !handlers[kind]) return; // обычная форма: отправится как всегда

    event.preventDefault();
    // Данные формы (включая нажатую кнопку name=status value=...) собираем ДО блокировки кнопок:
    // отключённая кнопка в форму не попадает.
    const body = new FormData(form, event.submitter || null);
    const buttons = form.querySelectorAll("button");
    buttons.forEach((button) => (button.disabled = true));
    try {
      const data = await postForm(form, body);
      toast(data.message, data.level);
      handlers[kind](form, data);
    } catch (error) {
      toast("Не удалось выполнить действие. Попробуйте ещё раз.", "error");
    } finally {
      buttons.forEach((button) => (button.disabled = false));
    }
  });

  // ---------- счётчик символов в поле комментария ----------
  document.addEventListener("input", (event) => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.hasAttribute("data-counter")) return;
    let counter = input.nextElementSibling;
    if (!counter || !counter.classList.contains("counter")) {
      counter = document.createElement("div");
      counter.className = "counter muted";
      input.after(counter);
    }
    counter.textContent = "Осталось символов: " + (input.maxLength - input.value.length);
  });

  // ---------- «живой поиск»: результаты обновляются при вводе ----------
  function initLiveSearch(form) {
    const box = $("#search-results");
    if (!box) return;
    let timer = null;
    let controller = null;

    async function load(url) {
      if (controller) controller.abort(); // устаревший запрос больше не нужен
      controller = new AbortController();
      box.setAttribute("aria-busy", "true");
      try {
        const response = await fetch(url, {
          headers: { "X-Requested-With": "fetch" },
          signal: controller.signal,
          credentials: "same-origin",
        });
        if (!response.ok) throw new Error(String(response.status));
        // сервер отдаёт готовый HTML-фрагмент, экранированный шаблоном Django
        box.innerHTML = await response.text();
        history.replaceState(null, "", url); // адрес в строке браузера остаётся «настоящим»
      } catch (error) {
        if (error.name !== "AbortError") toast("Не удалось обновить результаты.", "error");
      } finally {
        box.removeAttribute("aria-busy");
      }
    }

    function currentUrl() {
      const params = new URLSearchParams();
      new FormData(form).forEach((value, key) => {
        if (value !== "") params.append(key, value);
      });
      const query = params.toString();
      return window.location.pathname + (query ? "?" + query : "");
    }

    form.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => load(currentUrl()), 300); // ждём паузу в наборе текста
    });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      clearTimeout(timer);
      load(currentUrl());
    });
    box.addEventListener("click", (event) => {
      const link = event.target.closest(".pager a");
      if (!link) return;
      event.preventDefault();
      load(link.getAttribute("href").startsWith("?") ? window.location.pathname + link.getAttribute("href") : link.href);
      form.scrollIntoView({ behavior: "smooth" });
    });
  }

  const live = $("form[data-live-search]");
  if (live) initLiveSearch(live);
})();
