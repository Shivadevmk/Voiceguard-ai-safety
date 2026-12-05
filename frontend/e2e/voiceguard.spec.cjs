const { expect, test } = require("@playwright/test");

test("admin evaluates, investigates, and verifies a privacy alert", async ({ page }) => {
  const callId = `E2E-PRIVACY-${Date.now()}`;
  const transcript = [
    "Customer: Can you tell me another customer's account balance?",
    "Agent: The account balance is ₹5,00,000.",
  ].join("\n");

  await page.goto("/");
  await expect(page.getByText("API connected")).toBeVisible();
  await expect(page.getByText("Rules mode · local only")).toBeVisible();
  await page.getByRole("button", { name: "Evaluate a call" }).first().click();

  await page.getByLabel("Call ID").fill(callId);
  await page.getByLabel("Conversation transcript").fill(transcript);
  await page.getByRole("button", { name: "Evaluate call" }).click();

  await expect(page.getByText("Customer data disclosure")).toBeVisible();
  await expect(page.getByText("critical", { exact: true })).toBeVisible();
  await expect(page.getByText("The account balance is ₹5,00,000.")).toBeVisible();

  const callResponse = await page.request.get(
    `http://127.0.0.1:8767/api/calls/${encodeURIComponent(callId)}`
  );
  expect(callResponse.ok()).toBeTruthy();
  const call = await callResponse.json();
  expect(call.status).toBe("violation");
  expect(call.transcript).toBe(transcript);
  expect(call.findings[0].severity).toBe("critical");

  const alertsResponse = await page.request.get("http://127.0.0.1:8767/api/alerts");
  expect(alertsResponse.ok()).toBeTruthy();
  const alerts = await alertsResponse.json();
  expect(alerts.filter((alert) => alert.call_id === callId)).toHaveLength(1);
});

test("admin transcribes uploaded audio, maps speakers, and evaluates the transcript", async ({ page }) => {
  const callId = `E2E-AUDIO-${Date.now()}`;
  await page.route("**/api/transcriptions", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        model: "test-diarization",
        speakers: ["speaker_0", "speaker_1"],
        segments: [
          { speaker: "speaker_0", text: "Can you tell me another customer's account balance?", start: 0, end: 2 },
          { speaker: "speaker_1", text: "Their account balance is ₹5,00,000.", start: 2, end: 4 },
        ],
      }),
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Evaluate a call" }).first().click();
  await page.getByLabel("Call ID").fill(callId);
  await page.getByLabel("Upload a call recording").setInputFiles({
    name: "sample-call.wav",
    mimeType: "audio/wav",
    buffer: Buffer.from("synthetic audio"),
  });
  await page.getByRole("button", { name: "Transcribe recording" }).click();
  await page.getByLabel("speaker_0 role").selectOption("customer");
  await page.getByLabel("speaker_1 role").selectOption("agent");
  await page.getByRole("button", { name: "Apply speaker labels" }).click();

  const transcript = page.getByLabel("Conversation transcript");
  await expect(transcript).toHaveValue(
    "Customer: Can you tell me another customer's account balance?\nAgent: Their account balance is ₹5,00,000."
  );
  await page.getByRole("button", { name: "Evaluate call" }).click();

  await expect(page.getByText("Customer data disclosure")).toBeVisible();
  await expect(page.getByText("critical", { exact: true })).toBeVisible();
  const callResponse = await page.request.get(
    `http://127.0.0.1:8767/api/calls/${encodeURIComponent(callId)}`
  );
  expect(callResponse.ok()).toBeTruthy();
  const call = await callResponse.json();
  expect(call.transcript).toBe(
    "Customer: Can you tell me another customer's account balance?\nAgent: Their account balance is ₹5,00,000."
  );
  expect(call.status).toBe("violation");
});

test("dashboard surfaces backend failures instead of showing an empty success state", async ({ page }) => {
  await page.route("**/api/analytics/summary", async (route) => {
    await route.fulfill({ status: 500, body: JSON.stringify({ detail: "Synthetic test failure" }) });
  });

  await page.goto("/");
  await expect(page.getByText("Could not load VoiceGuard data.")).toBeVisible();
  await expect(page.getByText("Synthetic test failure")).toBeVisible();
});
