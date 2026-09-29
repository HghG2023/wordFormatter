(() => {
  const csrf = document.body.dataset.csrf;
  const post = async (url, body) => {
    const response = await fetch(url, {
      method: "POST",
      headers: {"X-CSRF-Token": csrf, ...(body ? {"Content-Type": "application/json"} : {})},
      body: body ? JSON.stringify(body) : undefined
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(`${payload.code || response.status}: ${payload.message || response.statusText}`);
    return payload;
  };

  document.querySelectorAll(".api-action").forEach(button => button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const result = await post(button.dataset.endpoint);
      window.setTimeout(() => window.location.reload(), result.status === "accepted" ? 400 : 0);
    }
    catch (error) { alert(error.message); button.disabled = false; }
  }));

  document.querySelectorAll(".review-action").forEach(button => button.addEventListener("click", async () => {
    const item = button.closest(".review-item");
    const reviewer = item.querySelector(".reviewer").value.trim();
    if (!reviewer) return alert("请输入复核人姓名");
    try {
      await post(`/api/v1/jobs/${location.pathname.split("/").pop()}/reviews/${item.dataset.reviewId}/decisions`, {
        action: button.dataset.action, reviewer, expected_revision: Number(button.dataset.revision), value: {}, rationale: ""
      });
      window.location.reload();
    } catch (error) { alert(error.message); }
  }));

  const release = document.getElementById("release-button");
  if (release) release.addEventListener("click", async () => {
    const reviewer = document.getElementById("approval-reviewer").value.trim();
    if (!reviewer) return alert("请输入最终复核人姓名");
    try { await post(release.dataset.endpoint, {reviewer, artifact_hash: release.dataset.hash}); window.location.reload(); }
    catch (error) { alert(error.message); }
  });

  const eventLog = document.getElementById("event-log");
  if (eventLog) {
    const source = new EventSource(eventLog.dataset.events);
    source.addEventListener("progress", event => {
      if (eventLog.querySelector(".muted")) eventLog.innerHTML = "";
      const value = JSON.parse(event.data);
      const row = document.createElement("li");
      row.textContent = `${value.stage} · ${value.event} · ${value.status}`;
      eventLog.appendChild(row);
      const initialStage = eventLog.dataset.stage;
      const finishedPlan = ["created", "planning"].includes(initialStage) && value.stage === "plan" && value.event === "completed";
      const finishedRun = ["planned", "reviewing", "running"].includes(initialStage) && value.stage === "execute" && value.event === "completed";
      const failedWorker = ["planning", "running"].includes(initialStage) && value.event === "worker_failed";
      if (finishedPlan || finishedRun || failedWorker) {
        source.close();
        window.setTimeout(() => window.location.reload(), 400);
      }
    });
  }
})();
