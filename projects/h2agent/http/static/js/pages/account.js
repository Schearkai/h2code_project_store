/* h2agent 自托管副本：同步自 project/sys/http/static/js/pages/account.js；h2agent 登录/账户页用同源脚本，避免依赖 sys 管理端口（公网不暴露 5888）。改动请同步两边并由 tests 校验。 */
/* Account page: own profile/password; role-gated user management (server enforces rules). */
(function () {
  "use strict";
  function ready(callback) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", callback);
    else callback();
  }
  ready(function () {
    var api = window.H2API || {};
    var ui = window.H2UI || {};
    var deleteTarget = "";

    function errorBox(form) {
      return form ? form.querySelector(".auth-error, [data-form-error]") : null;
    }
    function showError(box, message) {
      if (!box) return;
      box.textContent = message || "操作失败";
      box.hidden = false;
    }
    function clearError(box) {
      if (!box) return;
      box.hidden = true;
      box.textContent = "";
    }
    function setBusy(form, busy, text) {
      var button = form ? form.querySelector("button[type=submit]") : null;
      if (!button) return;
      if (!button.getAttribute("data-label")) button.setAttribute("data-label", button.textContent);
      button.disabled = busy;
      button.classList.toggle("is-loading", busy);
      button.textContent = busy ? (text || "处理中…") : button.getAttribute("data-label");
    }
    function reloadSoon(delay) {
      window.setTimeout(function () { window.location.reload(); }, delay || 700);
    }
    function toast(message, tone) {
      if (ui && typeof ui.toast === "function") ui.toast(message, tone || "success");
    }

    // -- own profile ----------------------------------------------------
    var profileForm = document.querySelector("[data-profile-form]");
    if (profileForm) {
      var profileError = errorBox(profileForm);
      profileForm.addEventListener("submit", function (event) {
        event.preventDefault();
        clearError(profileError);
        var email = (profileForm.querySelector("[name=email]") || {}).value || "";
        var phone = (profileForm.querySelector("[name=phone]") || {}).value || "";
        setBusy(profileForm, true, "保存中…");
        api.post("/api/account/profile", { email: email.trim(), phone: phone.trim() }).then(function () {
          toast("资料已保存", "success");
          reloadSoon(700);
        }).catch(function (error) {
          showError(profileError, (error && error.message) || "保存失败");
          setBusy(profileForm, false);
        });
      });
    }

    // -- own password ---------------------------------------------------
    var passwordForm = document.querySelector("[data-account-form]");
    if (passwordForm) {
      var passwordError = errorBox(passwordForm);
      passwordForm.addEventListener("submit", function (event) {
        event.preventDefault();
        clearError(passwordError);
        var oldValue = (passwordForm.querySelector("[name=old]") || {}).value || "";
        var newValue = (passwordForm.querySelector("[name=new]") || {}).value || "";
        var confirmValue = (passwordForm.querySelector("[name=confirm]") || {}).value || "";
        if (!oldValue) { showError(passwordError, "请输入当前密码"); return; }
        if (newValue.length < 8) { showError(passwordError, "新密码至少 8 位"); return; }
        if (newValue !== confirmValue) { showError(passwordError, "两次输入的新密码不一致"); return; }
        if (newValue === oldValue) { showError(passwordError, "新密码不能与当前密码相同"); return; }
        setBusy(passwordForm, true, "更新中…");
        api.post("/api/account/password", { old: oldValue, new: newValue }).then(function () {
          toast("密码已更新，当前会话已轮换", "success");
          reloadSoon(700);
        }).catch(function (error) {
          showError(passwordError, (error && error.message) || "修改失败");
          setBusy(passwordForm, false);
        });
      });
    }

    // -- add user -------------------------------------------------------
    var addForm = document.querySelector("[data-user-add-form]");
    if (addForm) {
      var addError = errorBox(addForm);
      addForm.addEventListener("submit", function (event) {
        event.preventDefault();
        clearError(addError);
        var username = ((addForm.querySelector("[name=username]") || {}).value || "").trim();
        var password = (addForm.querySelector("[name=password]") || {}).value || "";
        var role = (addForm.querySelector("[name=role]") || {}).value || "";
        var email = ((addForm.querySelector("[name=email]") || {}).value || "").trim();
        var phone = ((addForm.querySelector("[name=phone]") || {}).value || "").trim();
        if (!username) { showError(addError, "请输入用户名"); return; }
        if (password.length < 8) { showError(addError, "初始密码至少 8 位"); return; }
        if (!role) { showError(addError, "请选择权限"); return; }
        setBusy(addForm, true, "添加中…");
        api.post("/api/users/add", {
          username: username, password: password, role: role, email: email, phone: phone
        }).then(function (data) {
          toast("已添加用户 " + ((data && data.user && data.user.username) || username), "success");
          addForm.reset();
          reloadSoon(800);
        }).catch(function (error) {
          showError(addError, (error && error.message) || "添加失败");
          setBusy(addForm, false);
        });
      });
    }

    // -- reset other user's password ------------------------------------
    var resetForm = document.querySelector("[data-user-password-form]");
    if (resetForm) {
      var resetError = errorBox(resetForm);
      resetForm.addEventListener("submit", function (event) {
        event.preventDefault();
        clearError(resetError);
        var username = (resetForm.querySelector("[name=username]") || {}).value || "";
        var newValue = (resetForm.querySelector("[name=new_password]") || {}).value || "";
        var confirmValue = (resetForm.querySelector("[name=confirm]") || {}).value || "";
        if (!username) { showError(resetError, "请选择目标用户"); return; }
        if (newValue.length < 8) { showError(resetError, "新密码至少 8 位"); return; }
        if (newValue !== confirmValue) { showError(resetError, "两次输入的新密码不一致"); return; }
        setBusy(resetForm, true, "重置中…");
        api.post("/api/users/password", { username: username, new_password: newValue })
          .then(function (data) {
            var count = (data && data.sessions_revoked) || 0;
            toast("已重置 " + username + " 的密码，撤销 " + count + " 个会话", "success");
            resetForm.reset();
            setBusy(resetForm, false);
          }).catch(function (error) {
            showError(resetError, (error && error.message) || "重置失败");
            setBusy(resetForm, false);
          });
      });
    }

    // -- user table actions: pick target / delete -----------------------
    document.addEventListener("click", function (event) {
      var pick = event.target.closest ? event.target.closest("[data-user-pick]") : null;
      if (pick && resetForm) {
        var target = pick.getAttribute("data-user-pick") || "";
        var select = resetForm.querySelector("[name=username]");
        var input = resetForm.querySelector("[name=new_password]");
        if (select) select.value = target;
        clearError(errorBox(resetForm));
        resetForm.scrollIntoView({ behavior: "smooth", block: "center" });
        if (input) input.focus();
        return;
      }
      var remove = event.target.closest ? event.target.closest("[data-user-delete]") : null;
      if (remove) {
        deleteTarget = remove.getAttribute("data-user-delete") || "";
        var dialog = document.getElementById("user-delete-dialog");
        if (!dialog) return;
        var nameEl = dialog.querySelector("[data-delete-username]");
        if (nameEl) nameEl.textContent = deleteTarget;
        clearError(dialog.querySelector("[data-delete-error]"));
        if (typeof dialog.showModal === "function") dialog.showModal();
      }
    });

    var deleteDialog = document.getElementById("user-delete-dialog");
    if (deleteDialog) {
      var confirmButton = deleteDialog.querySelector("[data-user-delete-confirm]");
      var deleteError = deleteDialog.querySelector("[data-delete-error]");
      if (confirmButton) {
        confirmButton.addEventListener("click", function () {
          if (!deleteTarget) return;
          clearError(deleteError);
          confirmButton.disabled = true;
          confirmButton.classList.add("is-loading");
          api.post("/api/users/delete", { username: deleteTarget }).then(function () {
            toast("已删除用户 " + deleteTarget, "success");
            if (typeof deleteDialog.close === "function") deleteDialog.close();
            reloadSoon(700);
          }).catch(function (error) {
            showError(deleteError, (error && error.message) || "删除失败");
            confirmButton.disabled = false;
            confirmButton.classList.remove("is-loading");
          });
        });
      }
    }
  });
})();
