/**
 * DIZENA frontend API adapter (Phase 8)
 * Guest session cookies only — no secrets in the browser.
 * Include this script without replacing the existing UI.
 *
 * Usage:
 *   const api = new DizenaAPI('http://127.0.0.1:8000');
 *   await api.session();
 *   const project = await api.createProject(0, prompt);
 *   const result = await api.workflow(project.id);
 */
(function (global) {
  "use strict";

  const DEFAULT_BASE =
    (typeof location !== "undefined" &&
      location.port &&
      location.port !== "8000" &&
      "http://127.0.0.1:8000") ||
    (typeof location !== "undefined" && location.origin) ||
    "http://127.0.0.1:8000";

  function DizenaAPI(baseUrl) {
    this.base = (baseUrl || DEFAULT_BASE).replace(/\/$/, "");
    this.projectId = null;
  }

  DizenaAPI.prototype._req = async function (method, path, body, isForm) {
    const opts = { method: method, credentials: "include", headers: {} };
    if (body != null && !isForm) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    } else if (body != null && isForm) {
      opts.body = body;
    }
    const res = await fetch(this.base + path, opts);
    const ct = res.headers.get("content-type") || "";
    let data = null;
    if (ct.includes("application/json")) data = await res.json();
    else if (ct.includes("text/") || ct.includes("html")) data = await res.text();
    else if (res.ok) data = await res.blob();
    if (!res.ok) {
      const detail = (data && (data.detail || data.message)) || res.statusText;
      const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  };

  DizenaAPI.prototype.health = function () {
    return this._req("GET", "/api/health");
  };
  DizenaAPI.prototype.session = function () {
    return this._req("GET", "/api/session");
  };
  DizenaAPI.prototype.createProject = async function (mode, prompt, name) {
    const p = await this._req("POST", "/api/projects", {
      mode: mode,
      prompt: prompt || "",
      name: name || undefined,
    });
    this.projectId = p.id;
    return p;
  };
  DizenaAPI.prototype.getProject = function (id) {
    return this._req("GET", "/api/projects/" + (id || this.projectId));
  };
  DizenaAPI.prototype.listProjects = function () {
    return this._req("GET", "/api/projects");
  };
  DizenaAPI.prototype.updateProject = function (id, patch) {
    return this._req("PATCH", "/api/projects/" + (id || this.projectId), patch);
  };
  DizenaAPI.prototype.analyse = function (id) {
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/analyse", {});
  };
  DizenaAPI.prototype.getAnalysis = function (id) {
    return this._req("GET", "/api/projects/" + (id || this.projectId) + "/analysis");
  };
  DizenaAPI.prototype.saveClarifications = function (id, answers, merge) {
    return this._req("PUT", "/api/projects/" + (id || this.projectId) + "/clarifications", {
      answers: answers || {},
      merge: merge !== false,
    });
  };
  DizenaAPI.prototype.brief = function (id) {
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/brief", {});
  };
  DizenaAPI.prototype.workflow = function (id) {
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/workflow", {});
  };
  DizenaAPI.prototype.concepts = function (id) {
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/concepts", {});
  };
  DizenaAPI.prototype.website = function (id, body) {
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/website", body || {});
  };
  DizenaAPI.prototype.listVersions = function (id) {
    return this._req("GET", "/api/projects/" + (id || this.projectId) + "/versions");
  };
  DizenaAPI.prototype.currentVersion = function (id) {
    return this._req("GET", "/api/projects/" + (id || this.projectId) + "/versions/current");
  };
  DizenaAPI.prototype.saveDesign = function (id, versionId, designDocument, createNew) {
    return this._req(
      "PUT",
      "/api/projects/" + (id || this.projectId) + "/versions/" + versionId + "/design",
      {
        design_document: designDocument,
        create_new_version: !!createNew,
        label: createNew ? "Studio save" : undefined,
      }
    );
  };
  DizenaAPI.prototype.restoreVersion = function (id, versionId) {
    return this._req(
      "POST",
      "/api/projects/" + (id || this.projectId) + "/versions/" + versionId + "/restore",
      {}
    );
  };
  DizenaAPI.prototype.refine = function (id, instruction, versionId) {
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/refinements", {
      instruction: instruction,
      version_id: versionId || undefined,
    });
  };
  DizenaAPI.prototype.applyRefinement = function (id, proposalId) {
    return this._req(
      "POST",
      "/api/projects/" + (id || this.projectId) + "/refinements/" + proposalId + "/apply",
      {}
    );
  };
  DizenaAPI.prototype.discardRefinement = function (id, proposalId) {
    return this._req(
      "POST",
      "/api/projects/" + (id || this.projectId) + "/refinements/" + proposalId + "/discard",
      {}
    );
  };
  DizenaAPI.prototype.addUrlReference = function (id, url) {
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/references/url", {
      url: url,
    });
  };
  DizenaAPI.prototype.addSampleReference = function (id, sample) {
    return this._req(
      "POST",
      "/api/projects/" + (id || this.projectId) + "/references/sample",
      {
        name: sample.name,
        detail: sample.detail || "",
        colours: sample.colours || [],
        patterns: sample.patterns || [],
      }
    );
  };
  DizenaAPI.prototype.uploadReference = function (id, file) {
    const fd = new FormData();
    fd.append("file", file);
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/references/upload", fd, true);
  };
  DizenaAPI.prototype.research = function (id, query, limit) {
    return this._req("POST", "/api/projects/" + (id || this.projectId) + "/research", {
      query: query,
      limit: limit || 5,
    });
  };
  DizenaAPI.prototype.migrateLocal = function (localProject, localStudio) {
    return this._req("POST", "/api/projects/migrate", {
      local_project: localProject,
      local_studio: localStudio || null,
    });
  };
  DizenaAPI.prototype.exportHtmlUrl = function (id) {
    return this.base + "/api/projects/" + (id || this.projectId) + "/export/html";
  };
  DizenaAPI.prototype.exportZipUrl = function (id) {
    return this.base + "/api/projects/" + (id || this.projectId) + "/export/zip";
  };
  DizenaAPI.prototype.downloadExport = async function (id, kind) {
    const path =
      "/api/projects/" +
      (id || this.projectId) +
      "/export/" +
      (kind === "zip" ? "zip" : "html");
    const res = await fetch(this.base + path, { credentials: "include" });
    if (!res.ok) throw new Error("Export failed: " + res.status);
    return await res.blob();
  };

  global.DizenaAPI = DizenaAPI;
})(typeof window !== "undefined" ? window : globalThis);
