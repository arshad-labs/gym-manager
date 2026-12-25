document.addEventListener("DOMContentLoaded", () => {
  // 0. Show/hide password toggle
  document.querySelectorAll(".password-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.target);
      if (!input) return;
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      const icon = btn.querySelector("i");
      if (icon) {
        icon.classList.toggle("bi-eye", !isHidden);
        icon.classList.toggle("bi-eye-slash", isHidden);
      }
      btn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
    });
  });

  // 1. Double-submission protection on all POST forms
  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", () => {
      const buttons = form.querySelectorAll('button[type="submit"], input[type="submit"]');
      buttons.forEach((btn) => {
        if (!btn.dataset.originalText) {
          btn.dataset.originalText = btn.innerHTML;
        }
        btn.disabled = true;
        if (btn.tagName === "BUTTON") {
          btn.innerHTML =
            '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>Saving...';
        }
      });
    });
  });

  // 2. Instant search submit with small debounce on members list
  const searchInput = document.getElementById("member-search-input");
  if (searchInput && searchInput.form) {
    let timer = null;
    searchInput.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        searchInput.form.submit();
      }, 450);
    });
  }

  // 3. Live end-date & balance preview on Add Member and Renew forms
  const planSelect = document.getElementById("plan_id");
  const startInput = document.getElementById("start_date");
  const discountInput = document.getElementById("discount");
  const paidInput = document.getElementById("amount_paid");
  const previewBox = document.getElementById("membership-preview");

  if (planSelect && startInput && previewBox) {
    const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

    function formatIndianDate(d) {
      return `${d.getDate()} ${MONTHS_SHORT[d.getMonth()]} ${d.getFullYear()}`;
    }

    function formatINR(num) {
      const n = Math.max(0, Math.round(num));
      return "₹" + n.toLocaleString("en-IN");
    }

    function addMonthsMinusOneDay(dateStr, months) {
      const parts = dateStr.split("-");
      if (parts.length !== 3) return null;
      const y = parseInt(parts[0], 10);
      const m = parseInt(parts[1], 10) - 1;
      const d = parseInt(parts[2], 10);
      const targetMonth = m + months;
      const dt = new Date(y, targetMonth, d);
      // Clamp if month overflowed (e.g. Jan 31 + 1 month -> Feb 28/29)
      if (dt.getMonth() !== ((targetMonth % 12) + 12) % 12) {
        dt.setDate(0);
      }
      dt.setDate(dt.getDate() - 1);
      return dt;
    }

    let userEditedPaid = false;
    if (paidInput) {
      paidInput.addEventListener("input", () => {
        userEditedPaid = true;
        updatePreview();
      });
    }

    function updatePreview(syncPaid) {
      const opt = planSelect.options[planSelect.selectedIndex];
      if (!opt) return;
      const months = parseInt(opt.dataset.months || "1", 10);
      const price = parseFloat(opt.dataset.price || "0");
      const discount = parseFloat((discountInput && discountInput.value) || "0") || 0;
      const payable = Math.max(0, price - discount);

      if (syncPaid && paidInput && !userEditedPaid) {
        paidInput.value = String(Math.round(payable));
      }

      const paid = parseFloat((paidInput && paidInput.value) || "0") || 0;
      const due = Math.max(0, payable - paid);

      const endDt = startInput.value ? addMonthsMinusOneDay(startInput.value, months) : null;
      const endEl = document.getElementById("preview-end-date");
      const payableEl = document.getElementById("preview-payable");
      const dueEl = document.getElementById("preview-due");

      if (endEl) endEl.textContent = endDt ? formatIndianDate(endDt) : "—";
      if (payableEl) payableEl.textContent = formatINR(payable);
      if (dueEl) dueEl.textContent = formatINR(due);
    }

    planSelect.addEventListener("change", () => updatePreview(true));
    startInput.addEventListener("change", () => updatePreview(false));
    if (discountInput) discountInput.addEventListener("input", () => updatePreview(true));
    updatePreview(false);
  }
});
