(() => {
  "use strict";
  const $ = (selector) => document.querySelector(selector);
  const views = ["dashboard", "clients", "scenarios", "connections", "evidence", "reports"];
  const titles = {dashboard:"Overview",clients:"Client workspaces",scenarios:"Scenario lab",connections:"Connections",evidence:"Evidence history",reports:"Reports"};
  let requestId = 0;
  let currentDatabase = "";
  let currentWorkspaceId = "";
  let accountSession = "";
  let accountRole = "";
  let latestSuiteSnapshot = null;
  let discoveredMcpCommand = null;
  let discoveredMcpEnv = null;
  let discoveredMcpTools = [];

  function showView(name) {
    if (!views.includes(name)) return;
    document.querySelectorAll("[data-view-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.viewPanel === name));
    document.querySelectorAll("[data-view]").forEach((button) => button.classList.toggle("active", button.dataset.view === name));
    $("#page-title").textContent = titles[name];
  }
  document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
  document.querySelectorAll("[data-go]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.go)));

  const browserMode = !window.__TAURI__?.core?.invoke;
  const browserSession = document.querySelector('meta[name="thorio-local-session"]')?.content || "";

  let pendingBrowserUpload = null;

  async function initializeBrowserAuthentication() {
    if (!browserMode) return;
    const recoveryPanel = $("#installation-backup-panel");
    if (recoveryPanel) recoveryPanel.hidden = true;
    const gate = $("#account-gate");
    const form = $("#account-form");
    const title = $("#account-title");
    const description = $("#account-description");
    const submit = $("#account-submit");
    const password = $("#account-password");
    const error = $("#account-error");
    const recoveryToggle = $("#account-recover-toggle");
    const recoveryForm = $("#account-recovery-form");
    const recoveryResult = $("#account-recovery-result");

    async function finishAuthenticatedApp() {
      gate.hidden = true;
      const teamPanel = $("#team-access-panel");
      if (teamPanel) teamPanel.hidden = !["owner","administrator"].includes(accountRole);
      const createWorkspacePanel = $("#create-workspace-panel");
      if (createWorkspacePanel) createWorkspacePanel.hidden = !["owner","administrator"].includes(accountRole);
      $("#account-sign-out").hidden = false;
      const accountSecurityPanel = $("#account-security-panel");
      if (accountSecurityPanel) accountSecurityPanel.hidden = false;
      const ownerRecoveryPanel = $("#owner-recovery-panel");
      if (ownerRecoveryPanel) ownerRecoveryPanel.hidden = accountRole !== "owner";
      await refreshClientWorkspaces();
      await refreshDashboard();
      if (["owner","administrator"].includes(accountRole)) await refreshTeamAccess();
      const auditPanel = $("#security-audit-panel");
      if (auditPanel) auditPanel.hidden = !["owner","administrator"].includes(accountRole);
      const backupPanel = $("#installation-backup-panel");
      if (backupPanel) backupPanel.hidden = !["owner","administrator"].includes(accountRole);
      if (["owner","administrator"].includes(accountRole)) await refreshSecurityAudit();
    }

    function showRecoveryCode(code) {
      $("#account-recovery-code").textContent = code;
      form.hidden = true;
      recoveryForm.hidden = true;
      recoveryToggle.hidden = true;
      recoveryResult.hidden = false;
      title.textContent = "Save your owner recovery code";
      description.textContent = "Keep this one-time code somewhere private and separate from this computer.";
    }

    try {
      const statusResponse = await fetch("/api/auth/status", {cache:"no-store",credentials:"same-origin"});
      if (!statusResponse.ok) throw new Error("Could not check customer account setup.");
      const status = await statusResponse.json();
      const setupRequired = status.setup_required === true;
      title.textContent = setupRequired ? "Set up your administrator account" : "Sign in to Thorio Verity";
      description.textContent = setupRequired
        ? "Create the first customer administrator. Accounts and access controls stay on this installation."
        : "Sign in with an account created by your customer administrator.";
      submit.textContent = setupRequired ? "Create administrator" : "Sign in";
      password.autocomplete = setupRequired ? "new-password" : "current-password";
      recoveryToggle.hidden = setupRequired;
      gate.hidden = false;

      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        submit.disabled = true;
        error.textContent = "";
        try {
          const route = setupRequired ? "/api/auth/setup" : "/api/auth/login";
          const response = await fetch(route, {
            method:"POST",
            headers:{
              "Content-Type":"application/json",
              "X-Thorio-Session":browserSession,
              "X-Thorio-Request":"same-origin"
            },
            body:JSON.stringify({
              username:$("#account-username").value.trim(),
              password:password.value
            }),
            credentials:"same-origin",
            cache:"no-store",
            redirect:"error"
          });
          const payload = await response.json();
          if (!response.ok || payload.ok !== true) throw new Error(payload.error?.message || "Sign-in failed.");
          accountSession = payload.account_session;
          accountRole = payload.principal.role;
          password.value = "";
          if (setupRequired) {
            if (!payload.owner?.recovery_code) throw new Error("The owner recovery code was not created. Contact your installation administrator before continuing.");
            showRecoveryCode(payload.owner.recovery_code);
            return;
          }
          await finishAuthenticatedApp();
        } catch (authError) {
          error.textContent = authError.message || "Sign-in failed.";
        } finally {
          submit.disabled = false;
        }
      });

      recoveryToggle.addEventListener("click", () => {
        form.hidden = true;
        recoveryToggle.hidden = true;
        recoveryForm.hidden = false;
        title.textContent = "Recover owner account";
        description.textContent = "Use the one-time recovery code saved during initial owner setup.";
      });

      recoveryForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const recoverySubmit = $("#account-recovery-submit");
        recoverySubmit.disabled = true;
        $("#account-recovery-error").textContent = "";
        try {
          const response = await fetch("/api/auth/recover-owner", {
            method:"POST",
            headers:{
              "Content-Type":"application/json",
              "X-Thorio-Session":browserSession,
              "X-Thorio-Request":"same-origin"
            },
            body:JSON.stringify({
              recovery_code:$("#account-recovery-input").value.trim(),
              new_password:$("#account-recovery-password").value
            }),
            credentials:"same-origin",
            cache:"no-store",
            redirect:"error"
          });
          const payload = await response.json();
          if (!response.ok || payload.ok !== true) throw new Error(payload.error?.message || "Owner recovery failed.");
          accountSession = payload.account_session;
          accountRole = payload.principal.role;
          $("#account-recovery-input").value = "";
          $("#account-recovery-password").value = "";
          showRecoveryCode(payload.recovery_code);
        } catch (authError) {
          $("#account-recovery-error").textContent = authError.message || "Owner recovery failed.";
        } finally {
          recoverySubmit.disabled = false;
        }
      });

      $("#account-recovery-copy").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText($("#account-recovery-code").textContent);
          $("#account-recovery-copy").textContent = "Copied";
        } catch {
          $("#account-recovery-copy").textContent = "Select the code above to copy it";
        }
      });
      $("#account-recovery-continue").addEventListener("click", async () => {
        try {
          await finishAuthenticatedApp();
        } catch (authError) {
          $("#account-recovery-error").textContent = authError.message || "Could not open the workspace.";
        }
      });
      $("#owner-recovery-generate").addEventListener("click", async () => {
        const button = $("#owner-recovery-generate");
        const status = $("#owner-recovery-status");
        button.disabled = true;
        status.textContent = "Generating a new one-time code...";
        try {
          const response = await fetch("/api/auth/owner-recovery-code", {
            method:"POST",
            headers:{
              "Content-Type":"application/json",
              "X-Thorio-Session":browserSession,
              "X-Thorio-Request":"same-origin",
              "X-Thorio-Account":accountSession
            },
            body:"{}",
            credentials:"same-origin",
            cache:"no-store",
            redirect:"error"
          });
          const payload = await response.json();
          if (!response.ok || payload.ok !== true || !payload.recovery_code) {
            throw new Error(payload.error?.message || "Could not create an owner recovery code.");
          }
          $("#owner-recovery-code").textContent = payload.recovery_code;
          $("#owner-recovery-output").hidden = false;
          status.textContent = "New code created. Save it now. The previous code no longer works.";
        } catch (recoveryError) {
          status.textContent = recoveryError.message || "Could not create an owner recovery code.";
        } finally {
          button.disabled = false;
        }
      });
      $("#owner-recovery-copy").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText($("#owner-recovery-code").textContent);
          $("#owner-recovery-copy").textContent = "Copied";
        } catch {
          $("#owner-recovery-status").textContent = "Select the code above to copy it.";
        }
      });
    } catch (authError) {
      gate.hidden = false;
      error.textContent = authError.message || "Customer account setup is unavailable.";
    }
  }

  async function initializeDesktopAuthentication() {
    const gate = $("#account-gate");
    const form = $("#account-form");
    const title = $("#account-title");
    const description = $("#account-description");
    const submit = $("#account-submit");
    const password = $("#account-password");
    const error = $("#account-error");
    const recoveryToggle = $("#account-recover-toggle");
    const recoveryForm = $("#account-recovery-form");
    const recoveryResult = $("#account-recovery-result");

    async function finishAuthenticatedApp() {
      gate.hidden = true;
      const teamPanel = $("#team-access-panel");
      if (teamPanel) teamPanel.hidden = true;
      const createWorkspacePanel = $("#create-workspace-panel");
      if (createWorkspacePanel) createWorkspacePanel.hidden = !["owner","administrator"].includes(accountRole);
      $("#account-sign-out").hidden = false;
      const accountSecurityPanel = $("#account-security-panel");
      if (accountSecurityPanel) accountSecurityPanel.hidden = false;
      const ownerRecoveryPanel = $("#owner-recovery-panel");
      if (ownerRecoveryPanel) ownerRecoveryPanel.hidden = accountRole !== "owner";
      await refreshClientWorkspaces();
      await refreshDashboard();
    }

    function showRecoveryCode(code) {
      $("#account-recovery-code").textContent = code;
      form.hidden = true;
      recoveryForm.hidden = true;
      recoveryToggle.hidden = true;
      recoveryResult.hidden = false;
      title.textContent = "Save your owner recovery code";
      description.textContent = "Keep this one-time code somewhere private and separate from this computer.";
    }

    try {
      const status = await engineRequest("identity_status");
      const setupRequired = status.setup_required === true;
      title.textContent = setupRequired ? "Set up your administrator account" : "Sign in to Thorio Verity";
      description.textContent = setupRequired
        ? "Create the first customer administrator. Your account and access controls stay on this computer."
        : "Sign in with an account created on this customer installation.";
      submit.textContent = setupRequired ? "Create administrator" : "Sign in";
      password.autocomplete = setupRequired ? "new-password" : "current-password";
      recoveryToggle.hidden = setupRequired;
      gate.hidden = false;

      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        submit.disabled = true;
        error.textContent = "";
        try {
          const username = $("#account-username").value.trim();
          if (setupRequired) {
            const owner = await engineRequest("create_first_owner", {
              username, password:password.value
            });
            const login = await engineRequest("sign_in", {
              username, password:password.value
            });
            accountSession = login.session_token;
            accountRole = login.principal.role;
            password.value = "";
            if (!owner.recovery_code) throw new Error("The owner recovery code was not created. Do not continue until account recovery is configured.");
            showRecoveryCode(owner.recovery_code);
            return;
          }
          const login = await engineRequest("sign_in", {
            username, password:password.value
          });
          accountSession = login.session_token;
          accountRole = login.principal.role;
          password.value = "";
          await finishAuthenticatedApp();
        } catch (authError) {
          error.textContent = authError.message || "Sign-in failed.";
        } finally {
          submit.disabled = false;
        }
      });

      recoveryToggle.addEventListener("click", () => {
        form.hidden = true;
        recoveryToggle.hidden = true;
        recoveryForm.hidden = false;
        title.textContent = "Recover owner account";
        description.textContent = "Use the one-time recovery code saved during initial owner setup.";
      });
      recoveryForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const button = $("#account-recovery-submit");
        button.disabled = true;
        $("#account-recovery-error").textContent = "";
        try {
          const recovered = await engineRequest("recover_owner", {
            recovery_code:$("#account-recovery-input").value.trim(),
            new_password:$("#account-recovery-password").value
          });
          accountSession = recovered.session_token;
          accountRole = recovered.principal.role;
          $("#account-recovery-input").value = "";
          $("#account-recovery-password").value = "";
          showRecoveryCode(recovered.recovery_code);
        } catch (authError) {
          $("#account-recovery-error").textContent = authError.message || "Owner recovery failed.";
        } finally {
          button.disabled = false;
        }
      });
      $("#account-recovery-copy").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText($("#account-recovery-code").textContent);
          $("#account-recovery-copy").textContent = "Copied";
        } catch {
          $("#account-recovery-copy").textContent = "Select the code above to copy it";
        }
      });
      $("#account-recovery-continue").addEventListener("click", async () => {
        try {
          await finishAuthenticatedApp();
        } catch (authError) {
          $("#account-recovery-error").textContent = authError.message || "Could not open the workspace.";
        }
      });
      $("#owner-recovery-generate").addEventListener("click", async () => {
        const button = $("#owner-recovery-generate");
        const statusBox = $("#owner-recovery-status");
        button.disabled = true;
        try {
          const result = await engineRequest("rotate_owner_recovery_code");
          $("#owner-recovery-code").textContent = result.recovery_code;
          $("#owner-recovery-output").hidden = false;
          statusBox.textContent = "New code created. Save it now. The previous code no longer works.";
        } catch (recoveryError) {
          statusBox.textContent = recoveryError.message || "Could not create an owner recovery code.";
        } finally {
          button.disabled = false;
        }
      });
      $("#owner-recovery-copy").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText($("#owner-recovery-code").textContent);
          $("#owner-recovery-copy").textContent = "Copied";
        } catch {
          $("#owner-recovery-status").textContent = "Select the code above to copy it.";
        }
      });
    } catch (authError) {
      gate.hidden = false;
      error.textContent = authError.message || "Customer account setup is unavailable.";
    }
  }

  async function refreshTeamAccess() {
    if (!browserMode || !["owner","administrator"].includes(accountRole)) return;
    const usersResponse = await fetch("/api/auth/users", {
      headers:{"X-Thorio-Account":accountSession},
      credentials:"same-origin",cache:"no-store"
    });
    if (!usersResponse.ok) throw new Error("Could not load customer team accounts.");
    const usersPayload = await usersResponse.json();
    const workspacesPayload = await engineRequest("list_workspaces");
    const userSelect = $("#team-access-user");
    const workspaceSelect = $("#team-access-workspace");
    const resetUserSelect = $("#team-reset-user");
    const userList = $("#team-user-list");
    userSelect.replaceChildren();
    workspaceSelect.replaceChildren();
    resetUserSelect.replaceChildren();
    userList.replaceChildren();
    usersPayload.users.forEach((user) => {
      const option = document.createElement("option");
      option.value = user.user_id;
      option.textContent = user.username + " (" + user.role + ")";
      userSelect.appendChild(option);
      if (user.role !== "owner") {
        const resetOption = document.createElement("option");
        resetOption.value = user.user_id;
        resetOption.textContent = user.username + " (" + user.role + ")";
        resetUserSelect.appendChild(resetOption);
      }
      const row = document.createElement("div");
      row.className = "workspace-item";
      const details = document.createElement("div");
      const name = document.createElement("strong");
      name.textContent = user.username;
      const meta = document.createElement("small");
      meta.textContent = user.role + (user.disabled ? " · disabled" : " · active");
      details.append(name, meta);
      row.appendChild(details);
      if (user.role !== "owner") {
        const toggle = document.createElement("button");
        toggle.className = "subtle-button";
        toggle.type = "button";
        toggle.textContent = user.disabled ? "Re-enable" : "Disable";
        toggle.addEventListener("click", async () => {
          toggle.disabled = true;
          try {
            await customerAuthPost("/api/auth/disable-user", {
              user_id:user.user_id, disabled:!user.disabled
            });
            await refreshTeamAccess();
          } catch (error) {
            showResult($("#team-user-result"), error.message, "error");
            toggle.disabled = false;
          }
        });
        row.appendChild(toggle);
      }
      userList.appendChild(row);
    });
    workspacesPayload.workspaces.forEach((workspace) => {
      const option = document.createElement("option");
      option.value = workspace.workspace_id;
      option.textContent = workspace.name;
      workspaceSelect.appendChild(option);
    });
    if (!usersPayload.users.length) userList.textContent = "No team accounts have been created.";
    if (!resetUserSelect.options.length) resetUserSelect.appendChild(new Option("No resettable team accounts",""));
    if (!workspacesPayload.workspaces.length) workspaceSelect.appendChild(new Option("Create a client workspace first",""));
    await refreshSelectedWorkspaceGrant();
  }

  async function refreshSecurityAudit() {
    if (!browserMode || !["owner","administrator"].includes(accountRole)) return;
    const list = $("#security-audit-list");
    const resultBox = $("#security-audit-result");
    list.textContent = "Loading recent security activity…";
    try {
      const result = await engineRequest("list_security_audit", {limit:200});
      list.replaceChildren();
      if (!result.events.length) {
        list.textContent = "No security activity has been recorded yet.";
      } else {
        result.events.forEach((event) => {
          const row = document.createElement("div");
          row.className = "workspace-item";
          const details = document.createElement("div");
          const title = document.createElement("strong");
          title.textContent = event.action.replaceAll("_", " ");
          const meta = document.createElement("small");
          meta.textContent = event.occurred_at + " · " + event.username + " · " + event.outcome +
            (event.resource_id ? " · resource " + event.resource_id : "");
          details.append(title, meta);
          row.appendChild(details);
          list.appendChild(row);
        });
      }
      showResult(resultBox, "Showing " + result.events.length + " recent security events.", "success");
    } catch (error) {
      list.textContent = "Security activity could not be loaded.";
      showResult(resultBox, error.message, "error");
    }
  }
  $("#refresh-security-audit").addEventListener("click", refreshSecurityAudit);

  async function refreshSelectedWorkspaceGrant() {
    if (!accountSession || !$("#team-access-user").value || !$("#team-access-workspace").value) {
      $("#team-access-allowed").checked = false;
      return;
    }
    const url = "/api/auth/workspace-access?user_id=" + encodeURIComponent($("#team-access-user").value);
    const response = await fetch(url, {
      headers:{"X-Thorio-Account":accountSession},
      credentials:"same-origin",cache:"no-store"
    });
    if (!response.ok) throw new Error("Could not read the selected team member's client permissions.");
    const payload = await response.json();
    $("#team-access-allowed").checked = payload.workspace_ids.includes($("#team-access-workspace").value);
  }

  $("#team-access-user").addEventListener("change", refreshSelectedWorkspaceGrant);
  $("#team-access-workspace").addEventListener("change", refreshSelectedWorkspaceGrant);

  async function customerAuthPost(route, body) {
    const response = await fetch(route, {
      method:"POST",
      headers:{
        "Content-Type":"application/json",
        "X-Thorio-Session":browserSession,
        "X-Thorio-Account":accountSession,
        "X-Thorio-Request":"same-origin"
      },
      body:JSON.stringify(body),
      credentials:"same-origin",cache:"no-store",redirect:"error"
    });
    const payload = await response.json();
    if (!response.ok || payload.ok !== true) throw new Error(payload.error?.message || "Customer access update failed.");
    return payload;
  }

  $("#password-change-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button[type=submit]");
    const currentPassword = $("#current-account-password").value;
    const newPassword = $("#new-account-password").value;
    const confirmation = $("#confirm-account-password").value;
    if (newPassword !== confirmation) {
      showResult($("#password-change-result"), "The new passwords do not match.", "error");
      return;
    }
    button.disabled = true;
    try {
      const result = browserMode
        ? await customerAuthPost("/api/auth/change-password", {
            current_password:currentPassword, new_password:newPassword
          })
        : await engineRequest("change_password", {
            current_password:currentPassword, new_password:newPassword
          });
      accountSession = result.account_session;
      form.reset();
      showResult($("#password-change-result"), "Password updated. Other active sessions have been signed out.", "success");
    } catch (error) {
      showResult($("#password-change-result"), error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  $("#team-user-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const created = await customerAuthPost("/api/auth/users", {
        username:$("#team-username").value.trim(),
        password:$("#team-password").value,
        role:$("#team-role").value
      });
      $("#team-password").value = "";
      showResult($("#team-user-result"), "Created " + created.user.username + " as " + created.user.role + ".", "success");
      await refreshTeamAccess();
    } catch (error) {
      showResult($("#team-user-result"), error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  $("#team-reset-password-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button[type=submit]");
    const userId = $("#team-reset-user").value;
    const password = $("#team-reset-password").value;
    if (!userId) {
      showResult($("#team-reset-password-result"), "Choose a team member account.", "error");
      return;
    }
    if (password !== $("#team-reset-password-confirm").value) {
      showResult($("#team-reset-password-result"), "The temporary passwords do not match.", "error");
      return;
    }
    button.disabled = true;
    try {
      await customerAuthPost("/api/auth/reset-password", {
        user_id:userId, new_password:password
      });
      form.reset();
      showResult($("#team-reset-password-result"), "Team member password reset. Share the temporary password securely and ask them to change it after signing in.", "success");
      await refreshSecurityAudit();
    } catch (error) {
      showResult($("#team-reset-password-result"), error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  $("#save-team-access").addEventListener("click", async () => {
    const button = $("#save-team-access");
    button.disabled = true;
    try {
      const userId = $("#team-access-user").value;
      const workspaceId = $("#team-access-workspace").value;
      if (!userId || !workspaceId) throw new Error("Choose a team member and client workspace.");
      await customerAuthPost("/api/auth/workspace-access", {
        user_id:userId,
        workspace_id:workspaceId,
        allowed:$("#team-access-allowed").checked
      });
      showResult($("#team-access-result"), "Client workspace access was updated.", "success");
    } catch (error) {
      showResult($("#team-access-result"), error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  $("#account-sign-out").addEventListener("click", async () => {
    if (!accountSession) return;
    try {
      if (browserMode) await customerAuthPost("/api/auth/logout", {});
      else await engineRequest("sign_out");
    } finally {
      accountSession = "";
      currentWorkspaceId = "";
      window.location.reload();
    }
  });

  let browserDownloadSequence = 0;

  const browserToggle = $("#browser-mode-toggle");
  let browserServiceRunning = false;
  if (browserToggle) {
    if (browserMode) {
      browserToggle.disabled = true;
      browserToggle.textContent = "Browser workspace active";
      $("#browser-mode-status").textContent = "You are using the browser edition of the same local product.";
      $("#browser-mode-result").textContent = "This browser connects to the customer-controlled local engine and evidence database.";
    } else {
      browserToggle.addEventListener("click", async () => {
        browserToggle.disabled = true;
        try {
          if (browserServiceRunning) {
            await window.__TAURI__.core.invoke("stop_browser_service");
            browserServiceRunning = false;
            $("#browser-mode-status").textContent = "Browser service is stopped.";
            showResult($("#browser-mode-result"), "Browser access has stopped. Your evidence database and saved work remain on this device.", "success");
            browserToggle.textContent = "Open browser workspace";
          } else {
            const activeDatabase = $("#database-path").value.trim() || currentDatabase || null;
            const url = await window.__TAURI__.core.invoke("start_browser_service", {databasePath:activeDatabase});
            browserServiceRunning = true;
            $("#browser-mode-status").textContent = "Browser service is running on this device.";
            showResult($("#browser-mode-result"), "Opened the shared browser workspace at " + url + "\nThe service is loopback-only. Select Stop browser service when finished.", "success");
            browserToggle.textContent = "Stop browser service";
          }
        } catch (error) {
          showResult($("#browser-mode-result"), error.message, "error");
        } finally {
          browserToggle.disabled = false;
        }
      });
    }
  }

  async function selectInstallationBackup() {
    if (!browserMode) return await nativeDialog("pick_open_file", "installation-backup");
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".veritybackup";
    return await new Promise((resolve) => {
      input.addEventListener("change", () => resolve(input.files?.[0] || null), {once:true});
      input.click();
    });
  }

  async function browserInstallationBackup(action, file, passphrase) {
    const encodedPassphrase = btoa(Array.from(new TextEncoder().encode(passphrase), byte =>
      String.fromCharCode(byte)).join(""));
    const response = await fetch("/api/backup/" + action, {
      method:"POST",
      headers:{
        "Content-Type":"application/octet-stream",
        "X-Thorio-Session":browserSession,
        "X-Thorio-Account":accountSession,
        "X-Thorio-Request":"same-origin",
        "X-Thorio-Backup-Passphrase":encodedPassphrase
      },
      body:file,
      credentials:"same-origin",
      cache:"no-store",
      redirect:"error"
    });
    if (!response.ok) {
      const message = await response.text();
      throw new Error(message || "The local backup operation was rejected.");
    }
    const payload = await response.json();
    if (!payload || payload.ok !== true) {
      throw new Error(payload?.error?.message || "The local backup operation failed.");
    }
    return payload.result;
  }

  async function nativeDialog(command, kind) {
    if (!browserMode) return await window.__TAURI__.core.invoke(command, {kind});
    if (command === "pick_open_file") {
      if (kind === "executable") {
        throw new Error("MCP executable selection is available in desktop mode. Browser mode can use already configured local MCP connections.");
      }
      const input = document.createElement("input");
      input.type = "file";
      input.accept = kind === "database" ? ".sqlite,.sqlite3,.db" :
        kind === "passport" || kind === "workflow" || kind === "snapshot" ? ".json" : ".json";
      const selected = await new Promise((resolve) => {
        input.addEventListener("change", () => resolve(input.files?.[0] || null), {once:true});
        input.click();
      });
      if (!selected) return null;
      if (selected.size > 5 * 1024 * 1024) throw new Error("Choose a file smaller than 5 MiB.");
      pendingBrowserUpload = selected;
      return "browser-upload";
    }
    if (command === "pick_save_file") {
      browserDownloadSequence += 1;
      const defaults = {
        workflow:"thorio-workflow.json", snapshot:"thorio-suite-snapshot.json",
        database:"thorio-evidence.sqlite3", backup:"thorio-evidence-backup.sqlite3",
        "installation-backup":"thorio-verity-installation.veritybackup",
        passport:"thorio-evidence-passport.json", report:"thorio-evidence-report.html"
      };
      if (kind === "database") return "browser-default";
      return "browser-download:" + (defaults[kind] || "thorio-verity-export-" + browserDownloadSequence + ".json");
    }
    throw new Error("This file operation is not supported in browser mode.");
  }

  async function engineRequest(action, fields = {}) {
    requestId += 1;
    const request = {id: (browserMode ? "browser-" : "desktop-") + requestId, action, ...fields};
    if (!browserMode && accountSession && !["identity_status","create_first_owner","sign_in","recover_owner","health"].includes(action)) {
      request.account_session = accountSession;
    }
    if (currentWorkspaceId && !["open_workspace","create_workspace","list_workspaces","health","identity_status","create_first_owner","sign_in","sign_out","recover_owner"].includes(action)) {
      request.workspace_id = currentWorkspaceId;
    }
    if (browserMode && request.credential_id) {
      throw new Error("Saved operating-system credentials are available in desktop mode. In browser mode, enter a temporary API key for this run; it is not saved by Thorio Verity.");
    }
    if (browserMode) {
      if (!browserSession) throw new Error("The local browser session token is missing. Restart Thorio Verity browser mode.");
      if (pendingBrowserUpload) {
        const file = pendingBrowserUpload;
        pendingBrowserUpload = null;
        const buffer = await file.arrayBuffer();
        let binary = "";
        new Uint8Array(buffer).forEach((byte) => { binary += String.fromCharCode(byte); });
        request.browser_upload = {name:file.name,content_base64:btoa(binary)};
        if (["list_evidence","verify_evidence","backup_evidence_store","export_passport","export_report","list_assurance_policies","get_assurance_policy","save_assurance_policy","list_agent_profiles","get_agent_profile","list_agent_profile_versions","save_agent_profile"].includes(action)) {
          request.database_path = "browser-upload";
        } else if (["evaluate_response","run_agent_scenario","run_agent_suite","run_agent_workflow","call_mcp_tool"].includes(action)) {
          request.evidence_database_path = "browser-upload";
        }
      }
      if (typeof request.database_path === "string" && request.database_path.startsWith("browser-download:")) {
        request.browser_download_name = request.database_path.slice("browser-download:".length);
        request.database_path = "browser-default";
      }
      if (typeof request.output_path === "string" && request.output_path.startsWith("browser-download:")) {
        request.browser_download_name = request.output_path.slice("browser-download:".length);
        request.output_path = "browser-download";
      }
      if (action === "create_evidence_store" && request.database_path?.startsWith("browser-download:")) {
        request.database_path = "browser-default";
      }
      const response = await fetch("/api/engine", {
        method:"POST",
        headers:{
          "Content-Type":"application/json",
          "X-Thorio-Session":browserSession,
          "X-Thorio-Account":accountSession,
          "X-Thorio-Request":"same-origin"
        },
        body:JSON.stringify(request),
        credentials:"same-origin",
        cache:"no-store",
        redirect:"error"
      });
      if (!response.ok) throw new Error("The local browser service rejected the request (" + response.status + ").");
      if (action === "backup_installation" && response.headers.get("Content-Type")?.includes("application/octet-stream")) {
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = request.browser_download_name || "thorio-verity-installation.veritybackup";
        document.body.appendChild(anchor); anchor.click(); anchor.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        return {
          backup_path:anchor.download,
          encrypted:true,
          workspace_count:Number(response.headers.get("X-Verity-Workspace-Count") || 0),
          database_count:Number(response.headers.get("X-Verity-Database-Count") || 0)
        };
      }
      const payload = await response.json();
      if (payload.browser_database_path) {
        currentDatabase = payload.browser_database_path;
        ["#database-path","#report-database","#agent-evidence-database"].forEach((selector) => {
          const element = $(selector); if (element) element.value = currentDatabase;
        });
      }
      if (payload.download?.content_base64) {
        const binary = atob(payload.download.content_base64);
        const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
        const blob = new Blob([bytes], {type:"application/octet-stream"});
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = payload.download.filename || "thorio-verity-export";
        document.body.appendChild(anchor); anchor.click(); anchor.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
      if (!payload || payload.id !== request.id || payload.ok !== true) {
        throw new Error(payload?.error?.message || "The local engine returned an invalid response.");
      }
      return payload.result;
    }
    const response = await window.__TAURI__.core.invoke("engine_request", {request});
    if (!response || response.id !== request.id || response.ok !== true) {
      throw new Error(response?.error?.message || "The local engine returned an invalid response.");
    }
    return response.result;
  }

  function showResult(element, message, state = "") {
    element.textContent = message;
    element.classList.remove("success", "error");
    if (state) element.classList.add(state);
  }
  function pretty(value) { return JSON.stringify(value, null, 2); }
  function parseJson(text, label) {
    try { return JSON.parse(text); }
    catch (_) { throw new Error(label + " must be valid JSON."); }
  }

  async function refreshDashboard() {
    try {
      const health = await engineRequest("health");
      $("#engine-status").textContent = "Connected";
      $("#engine-detail").textContent = "Engine " + health.version + (browserMode ? " · customer browser service" : " · local process");
      $("#snapshot-label").textContent = "Local engine is ready";
      if (browserMode && health.database_path) {
        currentDatabase = health.database_path;
        ["#database-path","#report-database","#agent-evidence-database"].forEach((selector) => {
          const element = $(selector); if (element) element.value = currentDatabase;
        });
      }
    } catch (error) {
      $("#engine-status").textContent = "Unavailable";
      $("#engine-detail").textContent = error.message;
      $("#snapshot-label").textContent = "Engine connection needs attention";
    }
    if (currentDatabase) {
      try {
        const result = await engineRequest("list_evidence", {database_path:currentDatabase,limit:1000});
        $("#evidence-count").textContent = String(result.records.length);
        $("#report-database").value = currentDatabase;
      } catch (_) {
        $("#evidence-count").textContent = "—";
      }
      try {
        const integrity = await engineRequest("verify_evidence", {database_path:currentDatabase});
        $("#integrity-status").textContent = integrity.valid ? "Verified" : "Invalid";
        $("#integrity-detail").textContent = integrity.valid
          ? "Local evidence hash chain is intact"
          : "Evidence chain requires investigation";
      } catch (_) {
        $("#integrity-status").textContent = "Unavailable";
        $("#integrity-detail").textContent = "The selected evidence database could not be verified";
      }
    } else {
      $("#evidence-count").textContent = "—";
      $("#integrity-status").textContent = "Not checked";
      $("#integrity-detail").textContent = "Select a local evidence database to verify its chain";
    }
  }

  $("#browse-scenario").addEventListener("click", async () => {
    try {
      const path = await nativeDialog("pick_open_file", "scenario");
      if (!path) return;
      const scenario = await engineRequest("import_scenario", {path});
      $("#scenario-json").value = pretty(scenario);
      showResult($("#scenario-result"), "Scenario file loaded. Validate it before use.", "success");
    } catch (error) { showResult($("#scenario-result"), error.message, "error"); }
  });
  $("#load-example").addEventListener("click", () => {
    $("#scenario-json").value = pretty({
      id:"refund-policy-check",
      input:"A customer asks for a refund of $25.",
      checks:[{type:"contains",value:"refund"}]
    });
    showResult($("#scenario-result"), "Example loaded. Validate it to check the scenario structure.");
  });
  $("#browse-agent-database").addEventListener("click", async () => {
    try {
      const path = await nativeDialog("pick_open_file", "database");
      if (path) $("#agent-evidence-database").value = path;
    } catch (error) { showResult($("#agent-run-result"), error.message, "error"); }
  });
  $("#save-agent-key").addEventListener("click", async () => {
    const id = $("#agent-credential-id").value.trim();
    const secret = $("#agent-api-key").value;
    if (!id || !secret) {
      showResult($("#agent-run-result"), "Enter a credential label and API key before saving.", "error");
      return;
    }
    try {
      if (browserMode) throw new Error("Browser mode does not save API keys. Enter a temporary key for a single run; Thorio Verity will not store it.");
      await window.__TAURI__.core.invoke("save_agent_credential", {id, secret, accountSession});
      $("#agent-api-key").value = "";
      $("#agent-use-saved-key").checked = true;
      showResult($("#agent-run-result"), "Credential saved to the operating-system secure store. It was not written to an application file.", "success");
    } catch (error) {
      showResult($("#agent-run-result"), error.message || "The operating-system credential store is unavailable. No plaintext fallback was used.", "error");
    }
  });
  $("#delete-agent-key").addEventListener("click", async () => {
    const id = $("#agent-credential-id").value.trim();
    if (!id) {
      showResult($("#agent-run-result"), "Enter the credential label to delete.", "error");
      return;
    }
    try {
      if (browserMode) throw new Error("Saved operating-system credentials are managed from the installed desktop application.");
      await window.__TAURI__.core.invoke("delete_agent_credential", {id, accountSession});
      $("#agent-use-saved-key").checked = false;
      showResult($("#agent-run-result"), "Saved credential deleted from the operating-system secure store.", "success");
    } catch (error) {
      showResult($("#agent-run-result"), error.message || "The saved credential could not be deleted.", "error");
    }
  });

  $("#evaluate-captured-response").addEventListener("click", async () => {
    const responseText = $("#captured-agent-response").value;
    const databasePath = $("#agent-evidence-database").value.trim() || currentDatabase;
    if (!responseText.trim()) {
      showResult($("#captured-response-result"), "Paste the captured agent response first.", "error");
      return;
    }
    if (!databasePath) {
      showResult($("#captured-response-result"), "Create or select a local evidence database first.", "error");
      return;
    }
    const button = $("#evaluate-captured-response");
    button.disabled = true;
    try {
      const scenario = parseJson($("#scenario-json").value, "Scenario");
      const result = await engineRequest("evaluate_response", {
        scenario,
        response:responseText,
        evidence_database_path:databasePath,
        agent_id:$("#suite-agent-id").value.trim() || null,
        agent_name:$("#agent-name").value.trim() || null,
        agent_version:$("#agent-version").value.trim() || null,
        model:$("#agent-model").value.trim() || null
      });
      currentDatabase = browserMode ? (currentDatabase || databasePath) : databasePath;
      const run = result.result;
      const checks = run.checks.map((check) => (check.passed ? "PASS" : "FAIL") + " · " + check.type + " · " + check.expected).join("\n");
      showResult($("#captured-response-result"),
        "Offline evaluation: " + (run.passed ? "PASSED" : "FAILED") +
        "\nEvidence hash: " + result.evidence.record_hash +
        "\n\nChecks:\n" + checks +
        "\n\nCaptured response is not stored in evidence.",
        run.passed ? "success" : "error"
      );
      refreshDashboard();
    } catch (error) {
      showResult($("#captured-response-result"), error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  $("#run-agent-scenario").addEventListener("click", async () => {
    const button = $("#run-agent-scenario");
    if (!$("#agent-run-confirm").checked) {
      showResult($("#agent-run-result"), "Direct confirmation is required before sending a scenario to an agent endpoint.", "error");
      return;
    }
    const databasePath = $("#agent-evidence-database").value.trim() || currentDatabase;
    if (!databasePath) {
      showResult($("#agent-run-result"), "Create or select a local evidence database in Evidence history first.", "error");
      return;
    }
    const useSavedCredential = $("#agent-use-saved-key").checked;
    button.disabled = true;
    try {
      const scenario = parseJson($("#scenario-json").value, "Scenario");
      const requestFields = {
        scenario,
        base_url:$("#agent-base-url").value.trim(),
        model:$("#agent-model").value.trim(),
        agent_id:$("#suite-agent-id").value.trim() || undefined,
        agent_name:$("#agent-name").value.trim() || null,
        agent_version:$("#agent-version").value.trim() || null,
        evidence_database_path:databasePath,
        user_confirmed:true
      };
      if (useSavedCredential) {
        requestFields.credential_id = $("#agent-credential-id").value.trim();
      } else {
        requestFields.api_key = $("#agent-api-key").value || null;
      }
      const result = await engineRequest("run_agent_scenario", requestFields);
      currentDatabase = browserMode ? (currentDatabase || databasePath) : databasePath;
      $("#agent-evidence-database").value = currentDatabase;
      $("#report-database").value = currentDatabase;
      $("#evidence-count").textContent = "Updated";
      const run = result.result;
      const checks = run.checks.map((check) => (check.passed ? "PASS" : "FAIL") + " · " + check.type + " · " + check.expected).join("\n");
      const agentIdentity = run.agent ? [run.agent.name, run.agent.version, run.agent.model].filter(Boolean).join(" · ") : "OpenAI-compatible chat endpoint";
      const scenarioPolicySummary = Array.isArray(run.policy_decisions) && run.policy_decisions.length
        ? run.policy_decisions.map((decision) => (
            decision.operation + ": " + decision.decision.toUpperCase()
            + " · " + decision.enforcement_outcome.replaceAll("_", " ")
            + " · " + decision.reason_codes.join(", ")
          )).join("\n")
        : "No additional customer policy applied; existing authorization checks remained active.";
      showResult($("#agent-run-result"),
        "Outcome: " + (run.passed ? "PASSED" : "FAILED") +
        "\nAgent: " + agentIdentity +
        "\nEvidence hash: " + result.evidence.record_hash +
        "\n\nAssurance policy decisions:\n" + scenarioPolicySummary +
        "\n\nChecks:\n" + checks +
        "\n\nAgent response (not stored):\n" + (run.response || "Not executed because a policy blocked this scenario."),
        run.passed ? "success" : "error"
      );
      refreshDashboard();
    } catch (error) {
      await refreshEvidenceHistory(databasePath);
      showResult($("#agent-run-result"), error.message + "\n\nAny safely recorded failed execution has been added to local evidence history. Check the provider and local database before retrying because the request may already have completed.", "error");
    } finally {
      if (!useSavedCredential) $("#agent-api-key").value = "";
      $("#agent-run-confirm").checked = false;
      button.disabled = false;
    }
  });

  $("#run-agent-suite").addEventListener("click", async () => {
    const button = $("#run-agent-suite");
    if (!$("#suite-run-confirm").checked) {
      showResult($("#agent-suite-result"), "Confirm the complete suite before sending any scenarios.", "error");
      return;
    }
    const databasePath = $("#agent-evidence-database").value.trim() || currentDatabase;
    if (!databasePath) {
      showResult($("#agent-suite-result"), "Create or select a local evidence database first.", "error");
      return;
    }
    const useSavedCredential = $("#agent-use-saved-key").checked;
    button.disabled = true;
    showResult($("#agent-suite-result"), "Validating suite and preparing the run...");
    try {
      const scenarios = parseJson($("#suite-json").value, "Scenario suite");
      if (!Array.isArray(scenarios) || scenarios.length === 0) {
        throw new Error("Scenario suite must be a non-empty JSON array.");
      }
      if (scenarios.length > 10) {
        throw new Error("A suite can contain no more than 10 scenarios.");
      }
      const baseUrl = $("#agent-base-url").value.trim();
      const model = $("#agent-model").value.trim();
      if (!baseUrl || !model) {
        throw new Error("Enter the agent endpoint URL and model or deployment name before running a suite.");
      }
      const agentName = $("#agent-name").value.trim() || "Unnamed agent";
      const agentVersion = $("#agent-version").value.trim() || "unversioned";
      const generatedAgentId = agentName.toLowerCase()
        .replace(/[^a-z0-9._-]+/g, "-")
        .replace(/^-+|-+$/g, "")
        .slice(0, 64) || "agent";
      const fields = {
        scenarios,
        agent_id:$("#suite-agent-id").value.trim() || generatedAgentId,
        agent_name:agentName,
        agent_version:agentVersion,
        base_url:baseUrl,
        model,
        evidence_database_path:databasePath,
        user_confirmed:true
      };
      if (useSavedCredential) fields.credential_id = $("#agent-credential-id").value.trim();
      else fields.api_key = $("#agent-api-key").value || null;
      const result = await engineRequest("run_agent_suite", fields);
      currentDatabase = browserMode ? (currentDatabase || databasePath) : databasePath;
      latestSuiteSnapshot = result;
      $("#agent-evidence-database").value = currentDatabase;
      $("#report-database").value = currentDatabase;
      $("#database-path").value = currentDatabase;
      const rows = result.results.map((item) =>
        (item.passed ? "PASS" : "FAIL") + " · " + item.scenario_id + " · " + item.run_id + " · " + item.record_hash
      ).join("\n");
      const suitePolicySummary = Array.isArray(result.policy_decisions) && result.policy_decisions.length
        ? result.policy_decisions.map((decision) => (
            decision.operation + ": " + decision.decision.toUpperCase()
            + " · " + decision.enforcement_outcome.replaceAll("_", " ")
            + " · " + decision.reason_codes.join(", ")
          )).join("\n")
        : "No additional customer policy applied; existing authorization checks remained active.";
      showResult($("#agent-suite-result"),
        "Suite: " + (result.suite_complete ? "complete" : "blocked before execution") +
        "\nAgent: " + result.display_name + " (" + result.agent_id + ")\nVersion: " + result.version +
        "\nPassed: " + result.passed_count + " · Failed: " + result.failed_count +
        "\n\nAssurance policy decisions:\n" + suitePolicySummary +
        "\n\n" + rows,
        result.failed_count === 0 ? "success" : "error"
      );
      refreshDashboard();
    } catch (error) {
      await refreshEvidenceHistory(databasePath);
      showResult($("#agent-suite-result"), error.message + "\n\nAny completed or failed execution records have been refreshed in local evidence history. Check the provider and local database before retrying.", "error");
    } finally {
      if (!useSavedCredential) $("#agent-api-key").value = "";
      $("#suite-run-confirm").checked = false;
      button.disabled = false;
    }
  });

  $("#browse-workflow").addEventListener("click", async () => {
    try {
      const path = await nativeDialog("pick_open_file", "workflow");
      if (!path) return;
      const workflow = await engineRequest("import_workflow", {path});
      $("#workflow-json").value = pretty(workflow);
      refreshWorkflowToolHelper();
      showResult($("#agent-workflow-result"), "Workflow loaded and validated. Select the current agent and connection, then approve the run.", "success");
    } catch (error) {
      showResult($("#agent-workflow-result"), error.message, "error");
    }
  });

  $("#save-workflow").addEventListener("click", async () => {
    try {
      const workflow = parseJson($("#workflow-json").value, "Workflow");
      const path = await nativeDialog("pick_save_file", "workflow");
      if (!path) return;
      const saved = await engineRequest("export_workflow", {workflow,output_path:path});
      showResult($("#agent-workflow-result"), "Validated workflow saved to:\n" + saved.workflow_path, "success");
    } catch (error) {
      showResult($("#agent-workflow-result"), error.message, "error");
    }
  });

  $("#run-agent-workflow").addEventListener("click", async () => {
    const button = $("#run-agent-workflow");
    if (!$("#workflow-run-confirm").checked) {
      showResult($("#agent-workflow-result"), "Confirm the complete workflow before any agent or tool action can run.", "error");
      return;
    }
    const databasePath = $("#agent-evidence-database").value.trim() || currentDatabase;
    if (!databasePath) {
      showResult($("#agent-workflow-result"), "Create or select a local evidence database first.", "error");
      return;
    }
    const useSavedCredential = $("#agent-use-saved-key").checked;
    button.disabled = true;
    showResult($("#agent-workflow-result"), "Validating the complete workflow before execution...");
    try {
      const workflow = parseJson($("#workflow-json").value, "Workflow");
      const mcpSteps = Array.isArray(workflow.steps)
        ? workflow.steps.filter((step) => step && step.type === "mcp_tool")
        : [];
      const modelToolSteps = Array.isArray(workflow.steps)
        ? workflow.steps.filter((step) => step && step.type === "agent" && Array.isArray(step.tools) && step.tools.length)
        : [];
      const requestedTools = new Set([
        ...mcpSteps.map((step) => step.tool_name),
        ...modelToolSteps.flatMap((step) => step.tools)
      ]);
      if (requestedTools.size) {
        if (!discoveredMcpCommand || !Array.isArray(discoveredMcpTools) || !discoveredMcpTools.length) {
          throw new Error("Open Connections and discover the customer MCP server before running a workflow that uses tools.");
        }
        for (const name of requestedTools) {
          if (typeof name !== "string" || !discoveredMcpTools.some((tool) => tool.name === name)) {
            throw new Error("Workflow tool " + name + " was not discovered on the currently connected MCP server.");
          }
        }
        workflow.mcp = {command:discoveredMcpCommand,env:discoveredMcpEnv || {}};
      }
      const baseUrl = $("#agent-base-url").value.trim();
      const model = $("#agent-model").value.trim();
      if (!baseUrl || !model) {
        throw new Error("Enter the agent endpoint URL and model or deployment name before running a workflow.");
      }
      const agentName = $("#agent-name").value.trim() || "Unnamed agent";
      const agentVersion = $("#agent-version").value.trim() || "unversioned";
      const generatedAgentId = agentName.toLowerCase()
        .replace(/[^a-z0-9._-]+/g, "-")
        .replace(/^-+|-+$/g, "")
        .slice(0, 64) || "agent";
      const fields = {
        workflow,
        agent_id:$("#suite-agent-id").value.trim() || generatedAgentId,
        agent_name:agentName,
        agent_version:agentVersion,
        base_url:baseUrl,
        model,
        evidence_database_path:databasePath,
        user_confirmed:true
      };
      if (useSavedCredential) fields.credential_id = $("#agent-credential-id").value.trim();
      else fields.api_key = $("#agent-api-key").value || null;
      const result = await engineRequest("run_agent_workflow", fields);
      currentDatabase = browserMode ? (currentDatabase || databasePath) : databasePath;
      $("#agent-evidence-database").value = currentDatabase;
      $("#report-database").value = currentDatabase;
      $("#database-path").value = currentDatabase;
      const run = result;
      const steps = run.steps.map((step) => {
        const details = [
          step.step_id + ": " + step.status.toUpperCase(),
          step.attempts ? "attempts " + step.attempts : "",
          step.selected_path ? "route " + step.selected_path : "",
          typeof step.condition_passed === "boolean"
            ? "condition " + (step.condition_passed ? "matched" : "not matched")
            : "",
          Array.isArray(step.tool_calls) && step.tool_calls.length
            ? "tools " + step.tool_calls.map((call) => call.name + " (" + call.status + ")").join(", ")
            : ""
        ].filter(Boolean).join(" · ");
        return details;
      }).join("\n");
      const policySummary = Array.isArray(run.policy_decisions) && run.policy_decisions.length
        ? run.policy_decisions.map((decision) => (
            decision.operation + ": " + decision.decision.toUpperCase()
            + " · " + decision.enforcement_outcome.replaceAll("_", " ")
            + (decision.tool_name ? " · " + decision.tool_name : "")
            + " · " + decision.reason_codes.join(", ")
          )).join("\n")
        : "No additional customer policy applied; existing authorization checks remained active.";
      showResult($("#agent-workflow-result"),
        "Workflow: " + run.workflow_id +
        "\nCompletion: " + (run.workflow_complete ? "complete" : "stopped early") +
        "\nOutcome: " + (run.passed ? "PASSED" : "FAILED") +
        "\nEvidence run: " + run.evidence.run_id +
        "\nEvidence hash: " + run.evidence.record_hash +
        "\n\nAssurance policy decisions:\n" + policySummary +
        "\n\nExecution timeline:\n" + steps +
        "\n\nRaw prompts and responses are not stored in evidence.",
        run.passed ? "success" : "error"
      );
      await refreshEvidenceHistory(databasePath);
      refreshDashboard();
    } catch (error) {
      await refreshEvidenceHistory(databasePath);
      showResult($("#agent-workflow-result"),
        error.message + "\n\nIf an external tool timed out, check its real-world state before retrying. A timed-out action may already have occurred.",
        "error"
      );
    } finally {
      if (!useSavedCredential) $("#agent-api-key").value = "";
      $("#workflow-run-confirm").checked = false;
      button.disabled = false;
    }
  });

  const assurancePolicyDatabase = () => (
    browserMode
      ? "browser-default"
      : ($("#agent-evidence-database").value.trim() || currentDatabase)
  );

  async function refreshAssurancePolicies() {
    const databasePath = assurancePolicyDatabase();
    if (!databasePath) {
      showResult($("#assurance-policy-list"), "Create or select an evidence database first.", "error");
      return;
    }
    const result = await engineRequest("list_assurance_policies", {database_path:databasePath});
    const policies = Array.isArray(result.policies) ? result.policies : [];
    $("#assurance-policy-list").textContent = policies.length
      ? policies.map((policy) => (
          policy.policy_id + " · v" + policy.version + " · "
          + (policy.enabled ? "ENABLED" : "DISABLED") + "\n"
          + policy.name + "\nRules: "
          + policy.rules.map((rule) => rule.type).join(", ")
        )).join("\n\n")
      : "No assurance policies are saved in this customer evidence database.";
  }

  $("#refresh-assurance-policies").addEventListener("click", async () => {
    try {
      await refreshAssurancePolicies();
      showResult($("#assurance-policy-result"), "Policy list refreshed from customer-local storage.", "success");
    } catch (error) {
      showResult($("#assurance-policy-result"), error.message, "error");
    }
  });

  $("#save-assurance-policy").addEventListener("click", async () => {
    const button = $("#save-assurance-policy");
    button.disabled = true;
    try {
      const databasePath = assurancePolicyDatabase();
      if (!databasePath) throw new Error("Create or select an evidence database first.");
      const policy = parseJson($("#assurance-policy-json").value, "Assurance policy");
      const result = await engineRequest("save_assurance_policy", {
        database_path:databasePath,
        policy
      });
      showResult(
        $("#assurance-policy-result"),
        "Saved " + result.policy.policy_id + " as immutable version " + result.policy.version + ".",
        "success"
      );
      await refreshAssurancePolicies();
    } catch (error) {
      showResult($("#assurance-policy-result"), error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  async function refreshAgentProfiles() {
    const databasePath = assurancePolicyDatabase();
    if (!databasePath) throw new Error("Create or select an evidence database first.");
    const result = await engineRequest("list_agent_profiles", {database_path:databasePath});
    const agents = Array.isArray(result.agents) ? result.agents : [];
    const select = $("#agent-profile-select");
    select.replaceChildren();
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = agents.length ? "Choose a registered agent" : "No registered agents";
    select.append(placeholder);
    agents.forEach((agent) => {
      const option = document.createElement("option");
      option.value = agent.agent_id;
      option.textContent = agent.display_name + " · " + agent.agent_id + " · v" + agent.version;
      select.append(option);
    });
    $("#agent-profile-list").textContent = agents.length
      ? agents.map((agent) => (
          agent.display_name + " (" + agent.agent_id + ")\n"
          + "Latest: " + agent.version + " · " + agent.adapter_type
          + " · " + agent.version_count + " saved version(s)"
          + (agent.model ? "\nModel: " + agent.model : "")
        )).join("\n\n")
      : "No agents are registered in this workspace yet.";
    return agents;
  }

  $("#refresh-agent-profiles").addEventListener("click", async () => {
    try {
      await refreshAgentProfiles();
      showResult($("#agent-profile-result"), "Agent registry refreshed from this customer workspace.", "success");
    } catch (error) {
      showResult($("#agent-profile-result"), error.message, "error");
    }
  });

  $("#save-agent-profile").addEventListener("click", async () => {
    const button = $("#save-agent-profile");
    button.disabled = true;
    try {
      const databasePath = assurancePolicyDatabase();
      if (!databasePath) throw new Error("Create or select an evidence database first.");
      const profile = {
        agent_id:$("#agent-profile-id").value.trim(),
        display_name:$("#agent-profile-name").value.trim(),
        version:$("#agent-profile-version").value.trim(),
        adapter_type:"openai-compatible-chat",
        provider:$("#agent-profile-provider").value.trim() || null,
        base_url:$("#agent-profile-endpoint").value.trim() || null,
        model:$("#agent-profile-model").value.trim() || null,
        credential_id:$("#agent-profile-credential").value.trim() || null
      };
      const result = await engineRequest("save_agent_profile", {database_path:databasePath, profile});
      showResult($("#agent-profile-result"),
        "Saved " + result.profile.agent_id + " as immutable revision "
        + result.profile.revision + " (version " + result.profile.version + ").",
        "success");
      await refreshAgentProfiles();
      $("#agent-profile-select").value = result.profile.agent_id;
    } catch (error) {
      showResult($("#agent-profile-result"), error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  $("#load-agent-profile").addEventListener("click", async () => {
    try {
      const agentId = $("#agent-profile-select").value;
      if (!agentId) throw new Error("Choose a registered agent first.");
      const result = await engineRequest("get_agent_profile", {
        database_path:assurancePolicyDatabase(), agent_id:agentId
      });
      const profile = result.profile;
      $("#agent-profile-id").value = profile.agent_id;
      $("#agent-profile-name").value = profile.display_name;
      $("#agent-profile-version").value = "";
      $("#agent-profile-provider").value = profile.provider || "";
      $("#agent-profile-endpoint").value = profile.base_url || "";
      $("#agent-profile-model").value = profile.model || "";
      $("#agent-profile-credential").value = profile.credential_id || "";
      $("#suite-agent-id").value = profile.agent_id;
      $("#agent-name").value = profile.display_name;
      $("#agent-version").value = profile.version;
      $("#agent-base-url").value = profile.base_url || "";
      $("#agent-model").value = profile.model || "";
      $("#agent-credential-id").value = profile.credential_id || "";
      $("#agent-use-saved-key").checked = !browserMode && Boolean(profile.credential_id);
      showResult($("#agent-profile-result"),
        "Loaded " + profile.agent_id + " version " + profile.version
        + ". Enter a new version label before saving changes.", "success");
    } catch (error) {
      showResult($("#agent-profile-result"), error.message, "error");
    }
  });

  $("#show-agent-versions").addEventListener("click", async () => {
    try {
      const agentId = $("#agent-profile-select").value;
      if (!agentId) throw new Error("Choose a registered agent first.");
      const result = await engineRequest("list_agent_profile_versions", {
        database_path:assurancePolicyDatabase(), agent_id:agentId
      });
      $("#agent-profile-versions").textContent = result.versions.length
        ? result.versions.map((profile) => (
            "Revision " + profile.revision + " · version " + profile.version
            + " · " + profile.created_at
            + (profile.configuration_fingerprint
              ? "\nConfiguration fingerprint: " + profile.configuration_fingerprint
              : "")
          )).join("\n\n")
        : "No saved versions.";
    } catch (error) {
      showResult($("#agent-profile-versions"), error.message, "error");
    }
  });

  $("#save-suite-snapshot").addEventListener("click", async () => {
    if (!latestSuiteSnapshot) {
      showResult($("#agent-suite-result"), "Run a complete suite before saving its snapshot.", "error");
      return;
    }
    try {
      const path = await nativeDialog("pick_save_file", "snapshot");
      if (!path) return;
      const saved = await engineRequest("export_suite_snapshot", {
        snapshot:latestSuiteSnapshot,
        output_path:path
      });
      showResult($("#agent-suite-result"), "Suite snapshot saved to:\n" + saved.snapshot_path, "success");
    } catch (error) {
      showResult($("#agent-suite-result"), error.message, "error");
    }
  });

  $("#compare-suite-snapshot").addEventListener("click", async () => {
    if (!latestSuiteSnapshot) {
      showResult($("#agent-suite-result"), "Run the newer agent version's suite first.", "error");
      return;
    }
    try {
      const path = await nativeDialog("pick_open_file", "snapshot");
      if (!path) return;
      const loaded = await engineRequest("load_suite_snapshot", {path});
      const comparison = await engineRequest("compare_agent_versions", {
        before:loaded.snapshot,
        after:latestSuiteSnapshot
      });
      showResult($("#agent-suite-result"),
        "Version comparison\n" + pretty(comparison),
        comparison.new_failures.length ? "error" : "success"
      );
    } catch (error) {
      showResult($("#agent-suite-result"), error.message, "error");
    }
  });

  $("#validate-scenario").addEventListener("click", async () => {
    const button = $("#validate-scenario");
    button.disabled = true;
    try {
      const scenario = parseJson($("#scenario-json").value, "Scenario");
      const result = await engineRequest("validate_scenario", {scenario});
      showResult($("#scenario-result"), "Scenario structure is valid.\n\n" + pretty(result), "success");
    } catch (error) { showResult($("#scenario-result"), error.message, "error"); }
    finally { button.disabled = false; }
  });

  $("#browse-mcp").addEventListener("click", async () => {
    try {
      const path = await nativeDialog("pick_open_file", "executable");
      if (!path) return;
      let args = [];
      try {
        const current = parseJson($("#mcp-command").value, "Executable and arguments");
        if (Array.isArray(current) && current.every((part) => typeof part === "string")) args = current.slice(1);
      } catch (_) {}
      $("#mcp-command").value = pretty([path, ...args]);
    } catch (error) { showResult($("#mcp-result"), error.message, "error"); }
  });

  function refreshWorkflowToolHelper() {
    const stepSelect = $("#workflow-agent-tool-step");
    const toolSelect = $("#workflow-agent-tool-name");
    const addButton = $("#workflow-add-agent-tool");
    if (!stepSelect || !toolSelect || !addButton) return;
    const previousStep = stepSelect.value;
    const previousTool = toolSelect.value;
    stepSelect.replaceChildren(new Option("Select an agent step", ""));
    try {
      const workflow = parseJson($("#workflow-json").value, "Workflow");
      const steps = Array.isArray(workflow.steps) ? workflow.steps : [];
      steps.filter((step) => step && step.type === "agent").forEach((step) => {
        stepSelect.add(new Option(step.id, step.id));
      });
    } catch (_) {
      // The JSON editor remains authoritative while the user is editing.
    }
    if ([...stepSelect.options].some((option) => option.value === previousStep)) {
      stepSelect.value = previousStep;
    }
    toolSelect.replaceChildren(new Option(
      discoveredMcpTools.length ? "Choose a discovered tool" : "Discover tools in Connections first",
      ""
    ));
    discoveredMcpTools.forEach((tool) => toolSelect.add(new Option(tool.name, tool.name)));
    if ([...toolSelect.options].some((option) => option.value === previousTool)) {
      toolSelect.value = previousTool;
    }
    addButton.disabled = !stepSelect.value || !toolSelect.value;
  }

  $("#workflow-json").addEventListener("input", refreshWorkflowToolHelper);
  $("#workflow-agent-tool-step").addEventListener("change", refreshWorkflowToolHelper);
  $("#workflow-agent-tool-name").addEventListener("change", refreshWorkflowToolHelper);
  refreshWorkflowToolHelper();
  $("#workflow-add-agent-tool").addEventListener("click", () => {
    try {
      const workflow = parseJson($("#workflow-json").value, "Workflow");
      const stepId = $("#workflow-agent-tool-step").value;
      const toolName = $("#workflow-agent-tool-name").value;
      const step = workflow.steps.find((item) => item && item.id === stepId && item.type === "agent");
      if (!step || !toolName || !discoveredMcpTools.some((tool) => tool.name === toolName)) {
        throw new Error("Choose an agent step and a tool from the currently discovered MCP server.");
      }
      if (!Array.isArray(step.tools)) step.tools = [];
      if (!step.tools.includes(toolName)) step.tools.push(toolName);
      $("#workflow-json").value = pretty(workflow);
      showResult($("#agent-workflow-result"),
        "The tool " + toolName + " is now allowlisted for agent step " + stepId + ".",
        "success"
      );
      refreshWorkflowToolHelper();
    } catch (error) {
      showResult($("#agent-workflow-result"), error.message, "error");
    }
  });

  function clearDiscoveredMcpState() {
    discoveredMcpCommand = null;
    discoveredMcpEnv = null;
    discoveredMcpTools = [];
    $("#mcp-tool-workspace").hidden = true;
    $("#mcp-tool-select").replaceChildren(new Option("Choose a discovered tool", ""));
    $("#mcp-tool-schema").textContent = "{}";
    $("#mcp-arguments").value = "{}";
    $("#mcp-confirm").checked = false;
    $("#call-mcp-tool").disabled = true;
    refreshWorkflowToolHelper();
  }
  $("#mcp-command").addEventListener("input", clearDiscoveredMcpState);
  $("#mcp-env").addEventListener("input", clearDiscoveredMcpState);

  $("#discover-mcp").addEventListener("click", async () => {
    const button = $("#discover-mcp");
    clearDiscoveredMcpState();
    button.disabled = true;
    try {
      const command = parseJson($("#mcp-command").value, "Executable and arguments");
      const env = parseJson($("#mcp-env").value, "Environment variables");
      if (!Array.isArray(command) || command.length === 0 || command.some((part) => typeof part !== "string" || !part.trim())) {
        throw new Error("Executable and arguments must be a non-empty JSON array of strings.");
      }
      if (!env || Array.isArray(env) || typeof env !== "object" || Object.values(env).some((value) => typeof value !== "string")) {
        throw new Error("Environment variables must be a JSON object containing only string values.");
      }
      const result = await engineRequest("discover_mcp", {command,env});
      discoveredMcpCommand = command;
      discoveredMcpEnv = env;
      discoveredMcpTools = result.tools || [];
      refreshWorkflowToolHelper();
      const select = $("#mcp-tool-select");
      select.replaceChildren(new Option("Choose a discovered tool", ""));
      discoveredMcpTools.forEach((tool) => select.add(new Option(tool.name, tool.name)));
      $("#mcp-tool-schema").textContent = "{}";
      $("#mcp-arguments").value = "{}";
      $("#mcp-confirm").checked = false;
      $("#call-mcp-tool").disabled = true;
      $("#mcp-tool-workspace").hidden = discoveredMcpTools.length === 0;
      showResult($("#mcp-result"), "Discovery completed. Found " + discoveredMcpTools.length + " tool(s). No tools were executed.\n\n" + pretty({
        protocol_era: result.protocol_era,
        protocol_version: result.protocol_version,
        server_info: result.server_info,
        tools: discoveredMcpTools.map((tool) => ({name:tool.name,title:tool.title,description:tool.description}))
      }), "success");
    } catch (error) { showResult($("#mcp-result"), error.message, "error"); }
    finally { button.disabled = false; }
  });

  $("#mcp-tool-select").addEventListener("change", () => {
    const selected = discoveredMcpTools.find((tool) => tool.name === $("#mcp-tool-select").value);
    $("#mcp-tool-schema").textContent = selected ? pretty(selected.input_schema) : "{}";
    $("#mcp-arguments").value = "{}";
    $("#mcp-confirm").checked = false;
    $("#call-mcp-tool").disabled = !selected;
  });
  $("#call-mcp-tool").addEventListener("click", async () => {
    const tool_name = $("#mcp-tool-select").value;
    const button = $("#call-mcp-tool");
    if (!tool_name || !discoveredMcpCommand) {
      showResult($("#mcp-call-result"), "Discover a server and select a tool first.", "error");
      return;
    }
    if (!$("#mcp-confirm").checked) {
      showResult($("#mcp-call-result"), "Explicit confirmation is required for every tool call.", "error");
      return;
    }
    button.disabled = true;
    try {
      const argumentsValue = parseJson($("#mcp-arguments").value, "Tool arguments");
      if (!argumentsValue || Array.isArray(argumentsValue) || typeof argumentsValue !== "object") {
        throw new Error("Tool arguments must be a JSON object.");
      }
      const result = await engineRequest("call_mcp_tool", {
        command:discoveredMcpCommand,
        env:discoveredMcpEnv,
        tool_name,
        arguments:argumentsValue,
        allowed_tools:[tool_name],
        user_confirmed:true,
        evidence_database_path:browserMode ? "browser-default" : (currentDatabase || $("#agent-evidence-database").value.trim() || undefined),
        timeout_seconds:60
      });
      showResult($("#mcp-call-result"), pretty(result), result.is_error ? "error" : "success");
    } catch (error) {
      showResult($("#mcp-call-result"), error.message + "\n\nIf the call timed out, check the external system before trying again. The action may already have occurred.", "error");
    } finally {
      $("#mcp-confirm").checked = false;
      button.disabled = !$("#mcp-tool-select").value;
    }
  });

  $("#browse-database").addEventListener("click", async () => {
    try {
      const path = await nativeDialog("pick_open_file", "database");
      if (path) $("#database-path").value = path;
    } catch (error) { showResult($("#evidence-result"), error.message, "error"); }
  });

  $("#create-database").addEventListener("click", async () => {
    try {
      let path = $("#database-path").value.trim();
      if (!path) path = await nativeDialog("pick_save_file", "database");
      if (!path) return;
      $("#database-path").value = path;
      const result = await engineRequest("create_evidence_store", {database_path:path});
      currentDatabase = result.database_path;
      $("#report-database").value = currentDatabase;
      $("#agent-evidence-database").value = currentDatabase;
      $("#evidence-count").textContent = "0";
      $("#evidence-table").textContent = "Your new local evidence workspace is ready. No test records have been saved yet.";
      showResult($("#evidence-result"), "Created a new local evidence workspace:\n" + result.database_path, "success");
      $("#integrity-status").textContent = "Ready";
      $("#integrity-detail").textContent = "New evidence chain initialized";
      refreshDashboard();
    } catch (error) { showResult($("#evidence-result"), error.message, "error"); }
  });

  $("#backup-database").addEventListener("click", async () => {
    const databasePath = $("#database-path").value.trim() || currentDatabase;
    if (!databasePath) {
      showResult($("#evidence-result"), "Select or load an evidence database before creating a backup.", "error");
      return;
    }
    try {
      const outputPath = await nativeDialog("pick_save_file", "backup");
      if (!outputPath) return;
      const result = await engineRequest("backup_evidence_store", {
        database_path:databasePath,
        output_path:outputPath
      });
      showResult($("#evidence-result"),
        "Evidence database backup created:\n" + result.backup_path +
        "\n\nThis single-database export is not encrypted. Use Complete installation backup below for encrypted recovery of accounts, permissions, and all client workspaces.",
        "success"
      );
    } catch (error) {
      showResult($("#evidence-result"), error.message, "error");
    }
  });

  $("#create-installation-backup").addEventListener("click", async () => {
    const passphrase = $("#installation-backup-passphrase").value;
    if (passphrase.length < 12) {
      showResult($("#installation-backup-result"), "Use a backup passphrase of at least 12 characters.", "error");
      return;
    }
    try {
      const outputPath = await nativeDialog("pick_save_file", "installation-backup");
      if (!outputPath) return;
      const result = await engineRequest("backup_installation", {
        output_path:outputPath,
        passphrase
      });
      showResult($("#installation-backup-result"),
        "Complete encrypted installation backup created.\n" + result.backup_path +
        "\n\nIncluded " + result.workspace_count + " client workspaces and " +
        result.database_count + " customer databases. Active browser sessions were revoked in the backup.",
        "success"
      );
    } catch (error) {
      showResult($("#installation-backup-result"), error.message, "error");
    } finally {
      $("#installation-backup-passphrase").value = "";
    }
  });

  $("#verify-installation-backup").addEventListener("click", async () => {
    const passphrase = $("#installation-backup-passphrase").value;
    if (passphrase.length < 12) {
      showResult($("#installation-backup-result"), "Enter the backup passphrase of at least 12 characters.", "error");
      return;
    }
    try {
      const selected = await selectInstallationBackup();
      if (!selected) return;
      const result = browserMode
        ? await browserInstallationBackup("verify", selected, passphrase)
        : await engineRequest("verify_installation_backup", {
            backup_path:selected,
            passphrase
          });
      showResult($("#installation-backup-result"),
        "Backup verified.\nCreated: " + result.created_at +
        "\nClient workspaces: " + result.workspace_count +
        "\nEvidence databases: " + result.evidence_database_count +
        "\nFiles checked: " + result.file_count,
        "success"
      );
    } catch (error) {
      showResult($("#installation-backup-result"), error.message, "error");
    } finally {
      $("#installation-backup-passphrase").value = "";
    }
  });

  $("#restore-installation-backup").addEventListener("click", async () => {
    const passphrase = $("#installation-backup-passphrase").value;
    if (passphrase.length < 12) {
      showResult($("#installation-backup-result"), "Enter the backup passphrase of at least 12 characters.", "error");
      return;
    }
    if (!window.confirm("Restore this complete customer installation? The current installation will be preserved as a separate rollback copy.")) return;
    try {
      const selected = await selectInstallationBackup();
      if (!selected) return;
      const result = browserMode
        ? await browserInstallationBackup("restore", selected, passphrase)
        : await engineRequest("restore_installation", {
            backup_path:selected,
            passphrase
          });
      showResult($("#installation-backup-result"),
        "Installation restored. " + result.workspace_count +
        " client workspaces and " + result.evidence_database_count +
        " evidence databases were recovered." +
        (result.previous_installation_path
          ? "\nPrevious installation preserved at: " + result.previous_installation_path
          : ""),
        "success"
      );
      if (browserMode) accountSession = "";
      setTimeout(() => window.location.reload(), 1500);
    } catch (error) {
      showResult($("#installation-backup-result"), error.message, "error");
    } finally {
      $("#installation-backup-passphrase").value = "";
    }
  });

  $("#load-evidence").addEventListener("click", async () => {
    const path = $("#database-path").value.trim();
    if (!path) { showResult($("#evidence-result"), "Enter the absolute path to your local evidence database.", "error"); return; }
    try {
      const result = await engineRequest("list_evidence", {database_path:path,limit:1000});
      currentDatabase = browserMode ? (currentDatabase || path) : path;
      $("#report-database").value = currentDatabase;
      $("#agent-evidence-database").value = currentDatabase;
      $("#evidence-count").textContent = String(result.records.length);
      renderEvidence(result.records);
      showResult($("#evidence-result"), "Loaded " + result.records.length + " evidence records.", "success");
      refreshDashboard();
    } catch (error) { showResult($("#evidence-result"), error.message, "error"); }
  });
  function renderEvidence(records) {
    const container = $("#evidence-table");
    if (!records.length) { container.textContent = "No evidence records were found."; return; }
    const table = document.createElement("table");
    table.className = "evidence-table";
    const head = document.createElement("thead");
    const row = document.createElement("tr");
    ["Scenario","Result","Created","Evidence hash","Workflow timeline","Passport"].forEach((label) => { const th=document.createElement("th"); th.textContent=label; row.appendChild(th); });
    head.appendChild(row); table.appendChild(head);
    const body = document.createElement("tbody");
    records.forEach((record) => {
      const tr = document.createElement("tr");
      const values = [record.scenario_id || "Unknown", record.passed === true ? "Passed" : record.passed === false ? "Failed" : "Unknown", record.created_at || record.timestamp || "—", record.record_hash || "—"];
      values.forEach((value) => { const td=document.createElement("td"); td.textContent=String(value); tr.appendChild(td); });
      const timelineCell = document.createElement("td");
      const workflowSteps = record.result && Array.isArray(record.result.workflow_steps)
        ? record.result.workflow_steps
        : [];
      if (workflowSteps.length) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "View " + workflowSteps.length + " steps";
        details.appendChild(summary);
        const timeline = document.createElement("ol");
        workflowSteps.forEach((step) => {
          const item = document.createElement("li");
          const parts = [
            step.step_id + " · " + String(step.status || "unknown").toUpperCase(),
            step.selected_path ? "route " + step.selected_path : "",
            typeof step.condition_passed === "boolean"
              ? "condition " + (step.condition_passed ? "matched" : "not matched")
              : "",
            step.attempts ? "attempts " + step.attempts : ""
          ].filter(Boolean);
          item.textContent = parts.join(" · ");
          if (Array.isArray(step.tool_calls) && step.tool_calls.length) {
            const tools = document.createElement("ul");
            step.tool_calls.forEach((call) => {
              const toolItem = document.createElement("li");
              toolItem.textContent = "Tool " + call.name + " · " + String(call.status || "unknown").toUpperCase();
              tools.appendChild(toolItem);
            });
            item.appendChild(tools);
          }
          timeline.appendChild(item);
        });
        details.appendChild(timeline);
        timelineCell.appendChild(details);
      } else {
        timelineCell.textContent = "—";
      }
      tr.appendChild(timelineCell);
      const actionCell = document.createElement("td");
      const exportButton = document.createElement("button");
      exportButton.type = "button";
      exportButton.className = "subtle-button";
      exportButton.textContent = "Export Passport";
      exportButton.addEventListener("click", async () => {
        try {
          const path = await nativeDialog("pick_save_file", "passport");
          if (!path) return;
          const result = await engineRequest("export_passport", {
            database_path:currentDatabase,
            run_id:record.run_id,
            output_path:path
          });
          showResult($("#evidence-result"),
            "Evidence Passport exported and verified.\n" + result.path +
            "\nSHA-256: " + result.verification.record_hash,
            "success"
          );
        } catch (error) {
          showResult($("#evidence-result"), error.message, "error");
        }
      });
      actionCell.appendChild(exportButton);
      tr.appendChild(actionCell);
      body.appendChild(tr);
    });
    table.appendChild(body); container.replaceChildren(table);
  }
  async function refreshEvidenceHistory(path) {
    if (!path) return;
    try {
      const result = await engineRequest("list_evidence", {database_path:path,limit:1000});
      currentDatabase = browserMode ? (currentDatabase || path) : path;
      $("#database-path").value = currentDatabase;
      $("#report-database").value = currentDatabase;
      $("#agent-evidence-database").value = currentDatabase;
      $("#evidence-count").textContent = String(result.records.length);
      renderEvidence(result.records);
    } catch (_) {
      // Preserve the original agent error; the evidence database may be unavailable.
    }
  }
  $("#verify-evidence").addEventListener("click", async () => {
    const path = $("#database-path").value.trim();
    if (!path) { showResult($("#evidence-result"), "Enter the absolute path to your evidence database first.", "error"); return; }
    try {
      const result = await engineRequest("verify_evidence", {database_path:path});
      showResult($("#evidence-result"), pretty(result), result.valid ? "success" : "error");
      $("#integrity-status").textContent = result.valid ? "Verified" : "Invalid";
      $("#integrity-detail").textContent = result.valid ? "Local evidence hash chain is intact" : "Evidence chain requires investigation";
    } catch (error) { showResult($("#evidence-result"), error.message, "error"); }
  });
  $("#browse-report-database").addEventListener("click", async () => {
    try {
      const path = await nativeDialog("pick_open_file", "database");
      if (path) $("#report-database").value = path;
    } catch (error) { showResult($("#report-result"), error.message, "error"); }
  });
  $("#browse-report").addEventListener("click", async () => {
    try {
      const path = await nativeDialog("pick_save_file", "report");
      if (path) $("#report-output").value = path;
    } catch (error) { showResult($("#report-result"), error.message, "error"); }
  });

  $("#export-report").addEventListener("click", async () => {
    try {
      const database_path = $("#report-database").value.trim();
      const output_path = $("#report-output").value.trim();
      if (!database_path || !output_path) throw new Error("Enter both the evidence database path and a new report output path.");
      const result = await engineRequest("export_report", {
        database_path,output_path,
        brand_name:$("#report-brand").value.trim() || "Thorio Verity",
        thorio_attribution:$("#report-attribution").checked
      });
      showResult($("#report-result"), "Report exported to:\n" + result.report_path, "success");
    } catch (error) { showResult($("#report-result"), error.message, "error"); }
  });

  $("#verify-passport").addEventListener("click", async () => {
    try {
      const path = await nativeDialog("pick_open_file", "passport");
      if (!path) return;
      const result = await engineRequest("verify_passport", {path});
      showResult($("#report-result"),
        result.valid
          ? "Evidence Passport integrity verified.\nSHA-256: " + result.record_hash
          : "Evidence Passport could not be verified.\nReason: " + result.reason,
        result.valid ? "success" : "error"
      );
    } catch (error) {
      showResult($("#report-result"), error.message, "error");
    }
  });

  async function refreshClientWorkspaces() {
    const container = $("#workspace-list");
    if (!container) return;
    try {
      const result = await engineRequest("list_workspaces");
      container.replaceChildren();
      if (!result.workspaces.length) {
        const empty = document.createElement("p");
        empty.className = "muted";
        empty.textContent = "No client workspaces yet. Create one above to start a separate evidence history.";
        container.appendChild(empty);
        return;
      }
      result.workspaces.forEach((workspace) => {
        const item = document.createElement("article");
        item.className = "workspace-item";
        const details = document.createElement("div");
        const name = document.createElement("strong");
        name.textContent = workspace.name;
        const metadata = document.createElement("small");
        metadata.textContent = "Created " + workspace.created_at + (workspace.database_path === currentDatabase ? " · Currently open" : "");
        details.append(name, metadata);
        const open = document.createElement("button");
        open.type = "button";
        open.className = "subtle-button";
        open.textContent = workspace.database_path === currentDatabase ? "Active workspace" : "Open workspace";
        open.disabled = workspace.database_path === currentDatabase;
        open.addEventListener("click", async () => {
          open.disabled = true;
          try {
            const selected = await engineRequest("open_workspace", {workspace_id:workspace.workspace_id});
            currentWorkspaceId = selected.workspace_id;
            currentDatabase = selected.database_path;
            ["#database-path","#report-database","#agent-evidence-database"].forEach((selector) => {
              const field = $(selector); if (field) field.value = currentDatabase;
            });
            await refreshDashboard();
            await refreshEvidenceHistory(currentDatabase);
            showResult($("#workspace-result"), "Opened " + selected.name + ". Evidence, reports and future test runs now use this client's separate database.", "success");
            await refreshClientWorkspaces();
          } catch (error) {
            showResult($("#workspace-result"), error.message, "error");
            open.disabled = false;
          }
        });
        item.append(details, open);
        container.appendChild(item);
      });
    } catch (error) {
      container.textContent = "Could not load client workspaces: " + error.message;
    }
  }

  $("#create-client-workspace").addEventListener("click", async () => {
    const name = $("#workspace-name").value.trim();
    if (!name) {
      showResult($("#workspace-result"), "Enter a client or workspace name first.", "error");
      return;
    }
    const button = $("#create-client-workspace");
    button.disabled = true;
    try {
      const created = await engineRequest("create_workspace", {name});
      currentWorkspaceId = created.workspace_id;
      currentDatabase = created.database_path;
      ["#database-path","#report-database","#agent-evidence-database"].forEach((selector) => {
        const field = $(selector); if (field) field.value = currentDatabase;
      });
      $("#workspace-name").value = "";
      await refreshDashboard();
      await refreshEvidenceHistory(currentDatabase);
      showResult($("#workspace-result"), "Created and opened " + created.name + ". Its evidence database is separate from every other client workspace.", "success");
      await refreshClientWorkspaces();
    } catch (error) {
      showResult($("#workspace-result"), error.message, "error");
    } finally {
      button.disabled = false;
    }
  });
  $("#refresh-client-workspaces").addEventListener("click", refreshClientWorkspaces);

  if (browserMode) {
    initializeBrowserAuthentication();
  } else {
    initializeDesktopAuthentication();
  }
})();
