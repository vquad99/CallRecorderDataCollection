// Bank details and UPI ID on the participant form (D-176): a project that needs them holds Add
// until one or the other is typed; the bank details go together and are checked as typed; an
// edit sends them back only when there is something to send; the details window shows them whole
// to the people who may see them, the last digits to others.
// Requirements: PART-008, PART-012
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, renderAt, signedInAs, type Handler } from "../../test/fakeApi";
import {
  ALL_PERMISSIONS,
  PARTICIPANT,
  PROJECT,
  SPEAKER_INPUT,
  worldHandlers,
} from "../../test/world";

afterEach(() => vi.unstubAllGlobals());

const PAID_PROJECT = { ...PROJECT, payment_details_required: true };
const ADDED = {
  ...PARTICIPANT,
  id: "n1",
  participant_code: "P000003",
  display_label: "Chitra",
  consent_email: "Consent form emailed.",
};
const WHOLE = {
  account_holder: "Asha Kumari",
  account_number: "123456789012",
  ifsc: "SBIN0001234",
  upi_id: "asha@okaxis",
  masked: false,
};

type Box = ReturnType<typeof within>;
type User = ReturnType<typeof userEvent.setup>;
const labelled = (form: Box, label: string) => form.getByLabelText(new RegExp(`^${label}( \\*)?$`));

async function fillPerson(user: User, form: Box) {
  await user.type(form.getByLabelText(/Name or label/), "Chitra");
  await user.type(form.getByLabelText(/Email address/), "chitra@example.org");
  await user.selectOptions(form.getByLabelText(/^Language/), "hi");
  for (const f of SPEAKER_INPUT) {
    if (f.list) await user.selectOptions(labelled(form, f.label), f.value);
    else await user.type(labelled(form, f.label), f.value);
  }
}

function serve(project: typeof PROJECT, extra: Record<string, Handler> = {}) {
  return fakeApi(
    signedInAs(ALL_PERMISSIONS, {
      ...worldHandlers(),
      "GET /api/v1/projects/p1": () => [200, project],
      ...extra,
    }),
  );
}

const details = (participant: object) => ({
  participant,
  updated_at: "2026-12-04T10:00:00Z",
  added_by: null,
  projects: [],
  removed: null,
  link: null,
  consent_form: null,
  sessions: [],
  sessions_total: 0,
  minutes: null,
  calls: null,
});

describe("bank details and UPI ID (D-176)", () => {
  it("holds Add until bank details or a UPI ID is typed, and checks them as typed", async () => {
    const { calls } = serve(PAID_PROJECT, {
      "POST /api/v1/projects/p1/participants": () => [201, ADDED],
    });
    const user = userEvent.setup({ delay: null });
    renderAt("/projects/p1/participants");
    await user.click(await screen.findByRole("button", { name: "Add participant" }));
    const form = within(screen.getByRole("dialog", { name: "Add participant" }));
    await fillPerson(user, form);
    const add = form.getByRole("button", { name: "Add participant" });
    expect(form.getByRole("group", { name: "Payment details" })).toBeInTheDocument();
    expect(form.getByText(/Bank details or a UPI ID is needed, to pay them\./)).toBeInTheDocument();
    expect(add).toBeDisabled();
    expect(add).toHaveAccessibleDescription("Still to fill: Bank details or UPI ID.");
    // The bank details go together, each checked.
    await user.type(form.getByLabelText("Account number"), "1234 5678");
    expect(form.getByText("9 to 18 digits.")).toBeInTheDocument();
    expect(form.getByText("Needed with the account number and IFSC code.")).toBeInTheDocument();
    expect(add).toHaveAccessibleDescription("Correct the fields marked in red.");
    await user.type(form.getByLabelText("Account number"), "9012");
    await user.type(form.getByLabelText("Account holder name"), "Chitra Devi");
    await user.type(form.getByLabelText("IFSC code"), "sbin1001234");
    expect(form.getByText("11 characters, like SBIN0001234.")).toBeInTheDocument();
    await user.clear(form.getByLabelText("IFSC code"));
    await user.type(form.getByLabelText("IFSC code"), "sbin0001234");
    await user.type(form.getByLabelText("UPI ID"), "chitra");
    expect(form.getByText("Like name@bank.")).toBeInTheDocument();
    await user.type(form.getByLabelText("UPI ID"), "@ybl");
    expect(add).toBeEnabled();
    await user.click(add);
    expect(await screen.findByText("P000003 added. Consent form emailed.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
      account_holder: "Chitra Devi",
      account_number: "1234 56789012",
      ifsc: "sbin0001234",
      upi_id: "chitra@ybl",
    });
  }, 20000);

  it("adds someone without them where the project does not need them, sending none", async () => {
    const { calls } = serve(PROJECT, {
      "POST /api/v1/projects/p1/participants": () => [201, ADDED],
    });
    const user = userEvent.setup({ delay: null });
    renderAt("/projects/p1/participants");
    await user.click(await screen.findByRole("button", { name: "Add participant" }));
    const form = within(screen.getByRole("dialog", { name: "Add participant" }));
    await fillPerson(user, form);
    expect(form.getByText(/Bank details, a UPI ID or both, to pay them\./)).toBeInTheDocument();
    await user.click(form.getByRole("button", { name: "Add participant" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const body = calls.find((c) => c.method === "POST")?.body as Record<string, unknown>;
    for (const key of ["account_holder", "account_number", "ifsc", "upi_id"])
      expect(body).not.toHaveProperty(key);
  }, 20000);

  it("edits the saved details as they are and asks for them where they are missing", async () => {
    const saved = { ...PARTICIPANT, has_payment_details: true, payment: WHOLE };
    const missing = {
      ...PARTICIPANT,
      id: "b1",
      participant_code: "P000002",
      display_label: "Bina",
    };
    const { calls } = serve(PAID_PROJECT, {
      "GET /api/v1/projects/p1/participants": () => [
        200,
        { items: [saved, missing], total: 2, page: 1, page_size: 25 },
      ],
      "PATCH /api/v1/projects/p1/participants/a1": () => [200, saved],
    });
    const user = userEvent.setup({ delay: null });
    renderAt("/projects/p1/participants");
    const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Edit" }));
    const form = within(screen.getByRole("dialog", { name: "Edit P000001" }));
    expect(form.getByLabelText("Account number")).toHaveValue("123456789012");
    expect(form.getByLabelText("UPI ID")).toHaveValue("asha@okaxis");
    await user.click(form.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("P000001 saved.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({
      account_holder: "Asha Kumari",
      account_number: "123456789012",
      ifsc: "SBIN0001234",
      upi_id: "asha@okaxis",
    });
    // Someone saved before the rule gives them at their next edit.
    const other = (await screen.findByText("P000002")).closest("tr") as HTMLElement;
    await user.click(within(other).getByRole("button", { name: "Edit" }));
    const second = within(screen.getByRole("dialog", { name: "Edit P000002" }));
    expect(second.getByRole("button", { name: "Save changes" })).toHaveAccessibleDescription(
      "Still to fill: Bank details or UPI ID.",
    );
  }, 20000);

  it("shows them whole in the participant's details to the people who may see them", async () => {
    const block = await paymentBlock(WHOLE);
    expect(block.getByText("Asha Kumari")).toBeInTheDocument();
    expect(block.getByText("123456789012")).toBeInTheDocument();
    expect(block.getByText("SBIN0001234")).toBeInTheDocument();
    expect(block.getByText("asha@okaxis")).toBeInTheDocument();
    expect(block.queryByText(/Shown in part/)).toBeNull();
  });

  it("shows only the last digits to others who see the person", async () => {
    const block = await paymentBlock({
      account_holder: "",
      account_number: "••••9012",
      ifsc: "",
      upi_id: "as••••@okaxis",
      masked: true,
    });
    expect(block.getByText("••••9012")).toBeInTheDocument();
    expect(block.getByText("as••••@okaxis")).toBeInTheDocument();
    expect(block.queryByText("IFSC code")).toBeNull();
    expect(block.queryByText("Account holder")).toBeNull();
    expect(block.getByText(/Shown in part/)).toBeInTheDocument();
  });

  it("keeps a UPI ID holding the phone number where the phone is kept (D-187)", async () => {
    const block = await paymentBlock({ ...WHOLE, upi_id: "••••@ybl", upi_masked: true });
    expect(block.getByText("123456789012")).toBeInTheDocument();
    expect(block.getByText("••••@ybl")).toBeInTheDocument();
    expect(block.getByText(/only its bank is shown/)).toBeInTheDocument();
    expect(block.queryByText(/Shown in part/)).toBeNull();
  });

  it("does not send back a UPI ID it was not shown whole", async () => {
    const saved = {
      ...PARTICIPANT,
      has_payment_details: true,
      payment: { ...WHOLE, upi_id: "••••@ybl", upi_masked: true },
    };
    const { calls } = serve(PAID_PROJECT, {
      "GET /api/v1/projects/p1/participants": () => [
        200,
        { items: [saved], total: 1, page: 1, page_size: 25 },
      ],
      "PATCH /api/v1/projects/p1/participants/a1": () => [200, saved],
    });
    const user = userEvent.setup({ delay: null });
    renderAt("/projects/p1/participants");
    const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Edit" }));
    const form = within(screen.getByRole("dialog", { name: "Edit P000001" }));
    expect(form.queryByLabelText("UPI ID")).toBeNull();
    await user.click(form.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("P000001 saved.")).toBeInTheDocument();
    const body = calls.find((c) => c.method === "PATCH")?.body as Record<string, unknown>;
    for (const key of ["account_holder", "account_number", "ifsc", "upi_id"])
      expect(body).not.toHaveProperty(key);
  }, 20000);
});

/** The Payment details block of the details window, with these details. */
async function paymentBlock(payment: object) {
  serve(PROJECT, {
    "GET /api/v1/projects/p1/participants/a1/details": () => [
      200,
      details({ ...PARTICIPANT, has_payment_details: true, payment }),
    ],
  });
  renderAt("/participants");
  await userEvent.selectOptions(await screen.findByLabelText("Project"), "p1");
  const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
  await userEvent.click(within(row).getByRole("button", { name: "View" }));
  const panel = within(await screen.findByRole("dialog", { name: "Participant details" }));
  return within(await panel.findByRole("region", { name: "Payment details" }));
}
