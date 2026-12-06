import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
import { execFileSync } from "node:child_process";

test("administrator resets only the isolated demonstration dataset", async ({page}) => {
  await page.goto("/");
  await role(page,"Administrator");
  await page.goto("/settings");
  await page.getByRole("button",{name:"Reset demo data"}).click();
  await page.getByLabel("Type RESET DEMO to confirm").fill("RESET DEMO");
  await page.getByRole("button",{name:"Reset demonstration data"}).click();
  await expect(page.getByRole("heading",{name:"Administration overview"})).toBeVisible({timeout:30000});
  await page.goto("/bids");
  await expect(page.getByRole("heading",{name:"Bid register 66"})).toBeVisible();
});
const issues: string[] = [];
test.beforeEach(async ({ page }) => {
  issues.length = 0;
  page.on("pageerror", (e) => issues.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") issues.push(m.text());
  });
});
test.afterEach(() => expect(issues).toEqual([]));
async function role(page: Page, name: string) {
  await page.getByRole("button", { name: "Open account menu" }).click();
  await page.getByRole("button", { name, exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
}
test("officer dashboard, navigation, search and responsive layout", async ({
  page,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Procurement overview" }),
  ).toBeVisible();
  await expect(page.getByText("66", { exact: true }).first()).toBeVisible();
  await page.screenshot({
    path: resolve("../.test-output/dashboard-desktop.png"),
  });
  await page.getByLabel("Activity period").selectOption("14");
  await page.keyboard.press("Control+k");
  await page
    .getByPlaceholder("Search tenders, bids or documents")
    .fill("diagnostic");
  await expect(
    page
      .getByRole("dialog")
      .getByText("District hospital diagnostic equipment")
      .first(),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  for (const [path, heading] of Object.entries({
    tenders: "Tender register",
    bids: "Bid submissions",
    documents: "Document register",
    classification: "Document classification",
    ocr: "OCR extraction",
    compliance: "Compliance verification",
    risk: "Risk assessment",
    decisions: "Review & decisions",
    suppliers: "Supplier comparison",
    reports: "Reports",
    rules: "Compliance rules",
    sources: "Verification sources",
    audit: "Audit log",
    notifications: "Notifications",
    settings: "Settings",
    help: "Help & support",
  })) {
    await page.goto("/" + path);
    await expect(
      page.getByRole("heading", { name: heading, exact: true }).first(),
    ).toBeVisible();
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Procurement overview" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.screenshot({
    path: resolve("../.test-output/dashboard-mobile.png"),
  });
  await page.getByLabel("Open navigation").click();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Tenders", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Tender register" }),
  ).toBeVisible();
});
test("officer publishes, vendor submits evidence, officer reviews and exports", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Create tender" }).click();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByLabel("Tender title")).toBeVisible();
  await page
    .getByLabel("Tender title")
    .fill("Optical inspection microscope QA");
  await page
    .getByLabel("department", { exact: true })
    .fill("Research services");
  await page
    .getByLabel("category", { exact: true })
    .fill("Scientific equipment");
  await page
    .getByLabel("description", { exact: true })
    .fill("Optical instruments for a training laboratory.");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Add requirement" }).click();
  await page.getByLabel("Document category").selectOption("pan");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await page.getByRole("button", { name: "Confirm publish" }).click();
  await expect(page.getByText("Published", { exact: true })).toBeVisible();
  const tender = page.url();
  await role(page, "Vendor representative");
  await page.goto(tender);
  await page.getByRole("button", { name: "Start submission" }).click();
  await expect(
    page.getByRole("heading", { name: "Prepare submission" }),
  ).toBeVisible();
  const bid = page.url();
  await page.getByRole("button", { name: "Continue to declaration" }).click();
  await page.getByRole("button", { name: "Save & continue" }).click();
  const py =
    process.platform === "win32"
      ? ".venv/Scripts/python.exe"
      : ".venv/bin/python";
  const bytes = execFileSync(
    resolve("../backend", py),
    [
      "-c",
      "from app.demo_assets import make_evidence; import sys; sys.stdout.buffer.write(make_evidence('pan','Meridian Industrial Systems','DEMOP2100A','27DEMOP2100A1Z5')[0])",
    ],
    { cwd: resolve("../backend") },
  );
  await page
    .getByLabel("Upload pan", { exact: true })
    .setInputFiles({
      name: "supplier-pan.pdf",
      mimeType: "application/pdf",
      buffer: bytes,
    });
  await expect(page.getByText("supplier-pan.pdf · Completed")).toBeVisible();
  await page
    .getByRole("button", { name: "Review submission", exact: true })
    .click();
  await page.getByRole("button", { name: "Submit bid", exact: true }).click();
  await page.getByRole("button", { name: "Confirm submission" }).click();
  await expect(
    page.getByText("Submitted", { exact: true }).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Prepare submission" }),
  ).toHaveCount(0);
  await role(page, "Procurement officer");
  await page.goto(bid);
  await page.getByText("PAN declaration", { exact: true }).first().click();
  await page.getByRole("link", { name: "Inspect evidence" }).click();
  await expect(
    page.getByRole("heading", { name: "Extracted fields" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await expect(page.getByTitle("PDF evidence preview")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.goto(bid + "?tab=Decision");
  await page.getByLabel("Action", { exact: true }).selectOption("Approved");
  await page
    .getByLabel("Decision remarks")
    .fill("PAN check and declaration inspected.");
  await page.getByRole("button", { name: "Record decision" }).click();
  await page.getByRole("button", { name: "Confirm decision" }).click();
  await expect(
    page.getByText("PAN check and declaration inspected."),
  ).toBeVisible();
  await page.goto("/reports");
  await page.getByRole("button", { name: "Generate report" }).click();
  await page
    .getByLabel("Bid", { exact: true })
    .selectOption(bid.split("/").at(-1)!);
  const dl = page.waitForEvent("download");
  await page.getByRole("button", { name: "Generate & download" }).click();
  expect((await dl).suggestedFilename()).toMatch(/pdf$/);
});
test("administrator account, access controls, registration and password reset", async ({
  page,
}) => {
  await page.goto("/");
  await role(page, "Administrator");
  await page.goto("/users");
  await expect(
    page.getByRole("heading", { name: "Users & organizations" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Organizations", exact: true })
    .click();
  await expect(
    page.getByText("Central Procurement Office", { exact: true }),
  ).toBeVisible();
  await page.getByLabel("Open account menu").click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("link", { name: "Register as a vendor" }).click();
  await page.getByLabel("Full name").fill("Demonstration Vendor");
  await page
    .getByLabel("Organization", { exact: true })
    .fill("QA Optical Instruments");
  await page.getByLabel("Email address").fill("quality@example.test");
  await page
    .getByLabel("Password", { exact: true })
    .fill("Quality-test-password");
  await page.getByRole("button", { name: "Register vendor" }).click();
  await expect(
    page.getByRole("heading", { name: "Vendor overview" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Administration", exact: true })
    .click();
  await expect(
    page.getByRole("link", { name: "Users & organizations" }),
  ).toHaveCount(0);
  await page.goto("/users");
  await expect(
    page.getByRole("heading", { name: "Page unavailable" }),
  ).toBeVisible();
  await page.getByLabel("Open account menu").click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("link", { name: "Forgot password?" }).click();
  await page.getByLabel("Email address").fill("vendor@bidsure.demo");
  await page.getByRole("button", { name: "Request reset" }).click();
  await page
    .getByRole("link", { name: "Open demonstration reset link" })
    .click();
  await page.getByLabel("New password").fill("Updated-demo-password");
  await page.getByRole("button", { name: "Save password" }).click();
  await page.getByLabel("Email address").fill("vendor@bidsure.demo");
  await page
    .getByLabel("Password", { exact: true })
    .fill("Updated-demo-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Vendor overview" }),
  ).toBeVisible();
});
