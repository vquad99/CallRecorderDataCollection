// Consent online or by upload, and participants' scanned documents (D-144): adding someone with
// their signed consent form, what happens when an upload fails, the rows' "missing" badges, the
// Documents window, and the photos of the signed form and address proof on the task page (D-175).
// Requirements: PART-006, PART-008, PART-016, STOR-005, SEC-010
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeCamera, takePhoto } from "../../test/camera";
import { fakeApi, renderAt, signedInAs, type Handler } from "../../test/fakeApi";
import {
  ALL_PERMISSIONS,
  DOCUMENT,
  NO_DOCUMENTS,
  PARTICIPANT,
  PARTICIPANT_B,
  PROJECT,
  SPEAKER_INPUT,
  TASK,
  worldHandlers,
} from "../../test/world";

afterEach(() => vi.unstubAllGlobals());
afterEach(() => vi.restoreAllMocks());

const UPLOAD_PROJECT = { ...PROJECT, consent_mode: "UPLOAD" };
const BY_UPLOAD =
  "This project takes a signed consent form uploaded by staff: no consent form is emailed. Upload it with Documents.";
const ADDED = {
  ...PARTICIPANT,
  id: "n1",
  participant_code: "P000003",
  display_label: "Chitra",
  consent_status: null,
  has_consent_form: false,
  has_address_proof: false,
  consent_email: BY_UPLOAD,
};
const pdf = (name = "chitra-consent.pdf") =>
  new File(["%PDF-1.7 a signed form"], name, { type: "application/pdf" });

type Box = ReturnType<typeof within>;
const labelled = (form: Box, label: string) => form.getByLabelText(new RegExp(`^${label}( \\*)?$`));

/** Name, email, language and every speaker detail (D-143) of someone new. */
async function fillPerson(user: ReturnType<typeof userEvent.setup>, form: Box) {
  await user.type(form.getByLabelText(/Name or label/), "Chitra");
  await user.type(form.getByLabelText(/Email address/), "chitra@example.org");
  await user.selectOptions(form.getByLabelText(/^Language/), "hi");
  for (const f of SPEAKER_INPUT) {
    if (f.list) await user.selectOptions(labelled(form, f.label), f.value);
    else await user.type(labelled(form, f.label), f.value);
  }
}

function serve(extra: Record<string, Handler> = {}) {
  return fakeApi(
    signedInAs(ALL_PERMISSIONS, {
      ...worldHandlers(),
      "GET /api/v1/projects/p1": () => [200, UPLOAD_PROJECT],
      ...extra,
    }),
  );
}

/** The request the browser sent for an upload: its file and headers. */
function sent(fetchMock: ReturnType<typeof fakeApi>["fetchMock"], path: string) {
  const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith(path));
  const init = call?.[1];
  return { body: init?.body, headers: (init?.headers ?? {}) as Record<string, string> };
}

describe("signed consent forms and documents (D-144)", () => {
  it("takes the signed form when adding someone and uploads it once they are added", async () => {
    const { calls, fetchMock } = serve({
      "POST /api/v1/projects/p1/participants": () => [201, ADDED],
      "POST /api/v1/projects/p1/participants/n1/documents/consent-form": () => [201, DOCUMENT],
      "POST /api/v1/projects/p1/participants/n1/documents/address-proof": () => [
        201,
        { ...DOCUMENT, id: "d2", kind: "ADDRESS_PROOF", file_name: "proof.png" },
      ],
    });
    const user = userEvent.setup({ applyAccept: false, delay: null });
    renderAt("/projects/p1/participants");
    await user.click(await screen.findByRole("button", { name: "Add participant" }));
    const form = within(screen.getByRole("dialog", { name: "Add participant" }));
    await fillPerson(user, form);
    const add = form.getByRole("button", { name: "Add participant" });
    const scan = form.getByLabelText(/^Signed consent form \(scan, optional\)/);
    const proof = form.getByLabelText(/^Address proof \(optional now, needed before delivery\)/);
    // D-175: not required, the moderator photographs it when the session starts.
    expect(scan).not.toBeRequired();
    expect(proof).not.toBeRequired();
    expect(scan).toHaveAttribute("accept", expect.stringContaining("application/pdf"));
    expect(add).toBeEnabled();
    // A wrong type or a file over 10 MB is said under the box before anything is sent.
    await user.upload(scan, new File(["hello"], "notes.txt", { type: "text/plain" }));
    expect(form.getByText("Choose a PDF, JPEG or PNG file.")).toBeInTheDocument();
    expect(add).toBeDisabled();
    expect(add).toHaveAccessibleDescription("Correct the fields marked in red.");
    const big = pdf("huge.pdf");
    Object.defineProperty(big, "size", { value: 10 * 1024 * 1024 + 1 });
    await user.upload(scan, big);
    expect(form.getByText(/larger than 10 MB/)).toBeInTheDocument();
    expect(add).toBeDisabled();
    await user.upload(scan, pdf());
    await user.upload(proof, new File(["\x89PNG"], "proof.png", { type: "image/png" }));
    expect(add).toBeEnabled();
    await user.click(add);
    expect(
      await screen.findByText(
        "P000003 added. Signed consent form uploaded. Address proof uploaded.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Add participant" })).toBeNull();
    // The person first, then the files, each as itself with its name.
    const order = calls.filter((c) => c.method === "POST").map((c) => c.path);
    expect(order).toEqual([
      "/api/v1/projects/p1/participants",
      "/api/v1/projects/p1/participants/n1/documents/consent-form",
      "/api/v1/projects/p1/participants/n1/documents/address-proof",
    ]);
    const upload = sent(fetchMock, "/n1/documents/consent-form");
    expect(upload.body).toBeInstanceOf(File);
    expect(upload.headers["Content-Type"]).toBe("application/pdf");
    expect(upload.headers["X-File-Name"]).toBe("chitra-consent.pdf");
  }, 20000);

  it("keeps the person added when an upload fails and opens their documents to try again", async () => {
    let uploads = 0;
    serve({
      "POST /api/v1/projects/p1/participants": () => [201, ADDED],
      "POST /api/v1/projects/p1/participants/n1/documents/consent-form": () =>
        ++uploads === 1
          ? [
              422,
              {
                error: {
                  code: "INVALID_FILE_TYPE",
                  message: "Only PDF, JPEG or PNG files can be uploaded.",
                },
              },
            ]
          : [201, DOCUMENT],
      "GET /api/v1/projects/p1/participants/n1/documents": () => [
        200,
        { ...NO_DOCUMENTS, consent_mode: "UPLOAD", may_upload_consent_form: true },
      ],
    });
    const user = userEvent.setup({ applyAccept: false, delay: null });
    renderAt("/projects/p1/participants");
    await user.click(await screen.findByRole("button", { name: "Add participant" }));
    const form = within(screen.getByRole("dialog", { name: "Add participant" }));
    await fillPerson(user, form);
    await user.upload(form.getByLabelText(/^Signed consent form \(scan, optional\)/), pdf());
    await user.click(form.getByRole("button", { name: "Add participant" }));
    const docs = await screen.findByRole("dialog", { name: "Documents of P000003" });
    expect(await within(docs).findByRole("alert")).toHaveTextContent(
      "P000003 was added, but this could not be uploaded: Signed consent form: Only PDF, JPEG or PNG files can be uploaded. Upload it here.",
    );
    expect(screen.getByText(`P000003 added. ${BY_UPLOAD}`)).toBeInTheDocument();
    expect(within(docs).getAllByText("Consent form missing").length).toBeGreaterThan(0);
    await user.upload(within(docs).getByLabelText("Upload signed consent form"), pdf());
    expect(await within(docs).findByText("Signed consent form uploaded.")).toBeInTheDocument();
    expect(within(docs).queryByRole("alert")).toBeNull();
  }, 20000);

  it("asks only for the optional address proof in a project that takes consent online", async () => {
    serve({ "GET /api/v1/projects/p1": () => [200, PROJECT] });
    renderAt("/projects/p1/participants");
    await userEvent.click(await screen.findByRole("button", { name: "Add participant" }));
    const form = within(screen.getByRole("dialog", { name: "Add participant" }));
    expect(form.queryByLabelText(/Signed consent form/)).toBeNull();
    expect(form.getByLabelText(/^Address proof/)).not.toBeRequired();
  });

  it("marks what is missing on the rows and offers no consent email in an Upload project", async () => {
    serve({
      "GET /api/v1/projects/p1/participants": () => [
        200,
        {
          items: [
            { ...PARTICIPANT, consent_status: "UPLOADED", has_consent_form: true },
            {
              ...PARTICIPANT_B,
              consent_status: "NONE",
              has_consent_form: false,
              has_address_proof: true,
            },
          ],
          total: 2,
          page: 1,
          page_size: 25,
        },
      ],
    });
    renderAt("/participants");
    await userEvent.selectOptions(await screen.findByLabelText("Project"), "p1");
    const asha = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    const bina = screen.getByText("P000002").closest("tr") as HTMLElement;
    expect(within(asha).getByText("Form uploaded")).toBeInTheDocument();
    expect(within(asha).getByText("Address proof missing")).toBeInTheDocument();
    expect(within(asha).queryByText("Consent form missing")).toBeNull();
    // Said once: the consent column already reads "Consent form missing".
    expect(within(bina).getAllByText("Consent form missing")).toHaveLength(1);
    expect(within(bina).queryByText("Address proof missing")).toBeNull();
    expect(within(bina).getByRole("button", { name: "Documents" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Email consent form again" })).toBeNull();
    await userEvent.click(within(bina).getByRole("checkbox", { name: "Select P000002" }));
    const bar = screen.getByRole("group", { name: "Actions for selected participants" });
    expect(within(bar).queryByRole("button", { name: "Email consent form again" })).toBeNull();
  });

  it("shows both badges on the project's Participants tab", async () => {
    serve({
      "GET /api/v1/projects/p1/participants": () => [
        200,
        { items: [{ ...PARTICIPANT, consent_status: "NONE" }], total: 1, page: 1, page_size: 25 },
      ],
    });
    renderAt("/projects/p1/participants");
    const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    expect(within(row).getByText("Consent form missing")).toBeInTheDocument();
    expect(within(row).getByText("Address proof missing")).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: "Email consent form again" })).toBeNull();
  });

  it("lists the current files and earlier versions, opens one in a new tab and replaces one", async () => {
    const opened: { href: string; target: string }[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      opened.push({ href: this.href, target: this.target });
    });
    const earlier = {
      ...DOCUMENT,
      id: "d0",
      file_name: "first-scan.jpg",
      content_type: "image/jpeg",
      uploaded_by: "Mona Moderator",
      uploaded_at: "2026-11-20T05:00:00Z",
      replaced_by: "Ada Admin",
      replaced_at: "2026-11-21T05:00:00Z",
    };
    const proof = { ...DOCUMENT, id: "d2", kind: "ADDRESS_PROOF", file_name: "aadhaar.png" };
    let replaced = false;
    const { calls, fetchMock } = serve({
      "GET /api/v1/projects/p1/participants/a1/documents": () => [
        200,
        {
          ...NO_DOCUMENTS,
          consent_mode: "UPLOAD",
          consent_form: replaced ? { ...DOCUMENT, id: "d3", file_name: "better.pdf" } : DOCUMENT,
          address_proof: proof,
          earlier: [earlier],
          may_upload_consent_form: true,
        },
      ],
      "POST /api/v1/projects/p1/participants/a1/documents/d1/url": () => [
        200,
        { url: "https://storage.example/d1?X-Amz-Signature=x", expires_in: 300 },
      ],
      "POST /api/v1/projects/p1/participants/a1/documents/d0/url": () => [
        200,
        { url: "https://storage.example/d0?X-Amz-Signature=x", expires_in: 300 },
      ],
      "POST /api/v1/projects/p1/participants/a1/documents/consent-form": () => {
        replaced = true;
        return [201, { ...DOCUMENT, id: "d3", file_name: "better.pdf" }];
      },
    });
    renderAt("/projects/p1/participants");
    const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Documents" }));
    const docs = within(await screen.findByRole("dialog", { name: "Documents of P000001" }));
    // D-152: one table row per kind of document, View and Replace as icons in the row.
    const current = within(docs.getByRole("table", { name: "Documents" }));
    const form = within(current.getByRole("row", { name: /^Signed consent form/ }));
    expect(form.getByText("asha-consent.pdf")).toBeInTheDocument();
    expect(form.getByText(/by Ada Admin · 240 KB/)).toBeInTheDocument();
    const address = within(current.getByRole("row", { name: /^Address proof/ }));
    expect(address.getByText("aadhaar.png")).toBeInTheDocument();
    const history = docs.getByRole("region", { name: "Earlier versions" });
    expect(within(history).getByRole("row", { name: /first-scan.jpg/ })).toHaveTextContent(
      /^Signed consent formfirst-scan.jpg/,
    );
    expect(history).toHaveTextContent("by Mona Moderator");
    expect(history).toHaveTextContent("by Ada Admin");
    await userEvent.click(form.getByRole("button", { name: "View asha-consent.pdf" }));
    expect(
      await docs.findByText("asha-consent.pdf opened in a new tab. The link works for 5 minutes."),
    ).toBeInTheDocument();
    expect(opened).toEqual([
      { href: "https://storage.example/d1?X-Amz-Signature=x", target: "_blank" },
    ]);
    await userEvent.click(within(history).getByRole("button", { name: "View first-scan.jpg" }));
    await waitFor(() => expect(opened).toHaveLength(2));
    await userEvent.upload(form.getByLabelText("Replace signed consent form"), pdf("better.pdf"));
    expect(await docs.findByText("better.pdf")).toBeInTheDocument();
    expect(sent(fetchMock, "/a1/documents/consent-form").headers["X-File-Name"]).toBe("better.pdf");
    // The list behind the window is loaded again, with a word for the person.
    expect(await screen.findByText("Documents of P000001 updated.")).toBeInTheDocument();
    expect(
      calls.filter((c) => c.path.startsWith("/api/v1/projects/p1/participants?")).length,
    ).toBeGreaterThan(1);
  });

  it("says which task with QC holds the signed form when there is no Replace (D-201)", async () => {
    serve({
      "GET /api/v1/projects/p1/participants/a1/documents": () => [
        200,
        {
          ...NO_DOCUMENTS,
          consent_mode: "UPLOAD",
          consent_form: DOCUMENT,
          consent_form_held_by_qc: ["T000045"],
        },
      ],
    });
    renderAt("/projects/p1/participants");
    const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Documents" }));
    const docs = within(await screen.findByRole("dialog", { name: "Documents of P000001" }));
    const form = within(docs.getByRole("row", { name: /^Signed consent form/ }));
    expect(
      form.getByText(
        "T000045 is with QC: you can replace this form once QC decides, or when QC sends it back as Consent form to fix.",
      ),
    ).toBeInTheDocument();
    expect(form.queryByLabelText("Replace signed consent form")).not.toBeInTheDocument();
  });

  it("names another moderator's task with QC without its code (D-202)", async () => {
    serve({
      "GET /api/v1/projects/p1/participants/a1/documents": () => [
        200,
        { ...NO_DOCUMENTS, consent_mode: "UPLOAD", consent_form_held_by_other_tasks: 1 },
      ],
    });
    renderAt("/projects/p1/participants");
    const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Documents" }));
    const docs = within(await screen.findByRole("dialog", { name: "Documents of P000001" }));
    const form = within(docs.getByRole("row", { name: /^Signed consent form/ }));
    expect(
      form.getByText(
        "Another task with this person is with QC: you can upload this form once QC decides, or when QC sends it back as Consent form to fix.",
      ),
    ).toBeInTheDocument();
  });

  it("shows the Documents block in the participant's details", async () => {
    serve({
      "GET /api/v1/projects/p1/participants/a1/details": () => [
        200,
        {
          participant: { ...PARTICIPANT, consent_status: "UPLOADED", has_consent_form: true },
          updated_at: "2026-11-12T10:00:00Z",
          added_by: null,
          projects: [],
          removed: null,
          link: null,
          consent_form: null,
          sessions: [],
          sessions_total: 0,
          minutes: null,
          calls: null,
        },
      ],
      "GET /api/v1/projects/p1/participants/a1/documents": () => [
        200,
        { ...NO_DOCUMENTS, consent_mode: "UPLOAD", consent_form: DOCUMENT },
      ],
    });
    renderAt("/participants");
    await userEvent.selectOptions(await screen.findByLabelText("Project"), "p1");
    const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "View" }));
    const panel = within(await screen.findByRole("dialog", { name: "Participant details" }));
    expect(await panel.findByText("Consent: Form uploaded")).toBeInTheDocument();
    const block = panel.getByRole("region", { name: "Documents" });
    expect(await within(block).findByText("asha-consent.pdf")).toBeInTheDocument();
    expect(within(block).getByText("Address proof missing")).toBeInTheDocument();
  });

  it("uploads from the details in place: the window keeps its word and the list is reloaded", async () => {
    const details = (proof: boolean) => ({
      participant: { ...PARTICIPANT, consent_status: "UPLOADED", has_address_proof: proof },
      updated_at: "2026-11-12T10:00:00Z",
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
    let uploaded = false;
    const { calls } = serve({
      "GET /api/v1/projects/p1/participants/a1/details": () => [200, details(uploaded)],
      "GET /api/v1/projects/p1/participants/a1/documents": () => [
        200,
        {
          ...NO_DOCUMENTS,
          consent_mode: "UPLOAD",
          consent_form: DOCUMENT,
          address_proof: uploaded
            ? { ...DOCUMENT, id: "d2", kind: "ADDRESS_PROOF", file_name: "proof.png" }
            : null,
        },
      ],
      "POST /api/v1/projects/p1/participants/a1/documents/address-proof": () => {
        uploaded = true;
        return [201, { ...DOCUMENT, id: "d2", kind: "ADDRESS_PROOF", file_name: "proof.png" }];
      },
    });
    const user = userEvent.setup({ applyAccept: false, delay: null });
    renderAt("/participants");
    await user.selectOptions(await screen.findByLabelText("Project"), "p1");
    const row = (await screen.findByText("P000001")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "View" }));
    const panel = within(await screen.findByRole("dialog", { name: "Participant details" }));
    const block = panel.getByRole("region", { name: "Documents" });
    await user.upload(
      await within(block).findByLabelText("Upload address proof"),
      new File(["\x89PNG"], "proof.png", { type: "image/png" }),
    );
    // The details stay on screen (no loading in between), with the upload's own message.
    expect(await within(block).findByText("Address proof uploaded.")).toBeInTheDocument();
    expect(await within(block).findByText("proof.png")).toBeInTheDocument();
    expect(panel.queryByText("Loading the participant")).toBeNull();
    await waitFor(() =>
      expect(
        calls.filter((c) => c.path === "/api/v1/projects/p1/participants/a1/details"),
      ).toHaveLength(2),
    );
    // The list behind is loaded again, with a word for the person.
    expect(await screen.findByText("Documents of P000001 updated.")).toBeInTheDocument();
    expect(
      calls.filter((c) => c.path.startsWith("/api/v1/projects/p1/participants?")).length,
    ).toBeGreaterThan(1);
  }, 20000);
});

describe("the photos at the start of a session (D-144, D-175)", () => {
  // A session started in a project that takes signed paper forms: A's form and address proof are
  // on file, B has neither.
  const photoTask = (extra: Record<string, unknown> = {}) => ({
    ...TASK,
    status: "IN_PROGRESS",
    consent_mode: "UPLOAD",
    allowed_transitions: ["RECORDED", "ON_HOLD", "CANCELLED"],
    consent_missing: ["B"],
    address_proof_missing: ["B"],
    participant_a: {
      ...TASK.participant_a,
      consent_status: "UPLOADED",
      consent_form: DOCUMENT,
      can_upload_consent_form: true,
      has_address_proof: true,
      can_upload_address_proof: true,
    },
    participant_b: {
      ...TASK.participant_b,
      consent_status: null,
      consent_at: null,
      may_record: false,
      consent_form: null,
      can_upload_consent_form: true,
      has_address_proof: false,
      can_upload_address_proof: true,
    },
    ...extra,
  });

  it("has the moderator photograph B's form and address proof, then opens the recorder", async () => {
    fakeCamera();
    let form = false;
    let proof = false;
    const { calls } = fakeApi(
      signedInAs(["tasks.view"], {
        ...worldHandlers(),
        "GET /api/v1/tasks/t1": () => [
          200,
          photoTask({
            consent_missing: form ? [] : ["B"],
            address_proof_missing: proof ? [] : ["B"],
            participant_b: {
              ...photoTask().participant_b,
              ...(form
                ? {
                    consent_status: "UPLOADED",
                    may_record: true,
                    consent_form: { ...DOCUMENT, id: "d9", file_name: "consent-form.jpg" },
                  }
                : {}),
              has_address_proof: proof,
            },
          }),
        ],
        "POST /api/v1/projects/p1/participants/b1/documents/consent-form": () => {
          form = true;
          return [201, { ...DOCUMENT, id: "d9", file_name: "consent-form.jpg" }];
        },
        "POST /api/v1/projects/p1/participants/b1/documents/address-proof": () => {
          proof = true;
          return [201, { ...DOCUMENT, id: "d10", kind: "ADDRESS_PROOF" }];
        },
      }),
    );
    renderAt("/tasks/t1");
    const card = await screen.findByRole(
      "region",
      { name: "Photos before recording" },
      { timeout: 5000 },
    );
    const rows = () =>
      within(card)
        .getAllByRole("listitem")
        .map((li) => li.textContent);
    expect(rows()).toEqual([
      expect.stringMatching(/^Participant AP000001.*Signed consent formSaved$/),
      expect.stringMatching(/^Participant AP000001.*Address proofSaved$/),
      expect.stringMatching(/^Participant BP000002.*Signed consent formPhoto needed/),
      expect.stringMatching(/^Participant BP000002.*Address proofPhoto needed/),
    ]);
    // Nothing is emailed in a project that takes signed paper forms.
    expect(within(card).queryByRole("button", { name: /Email consent form/ })).toBeNull();
    // The recorder waits for the photos; the steps say so.
    expect(screen.getByRole("button", { name: "Open the recorder" })).toHaveAccessibleDescription(
      "Waiting for the photos of both people's signed consent form and address proof.",
    );
    expect(
      screen.getByText("Photograph both people's signed consent form and address proof"),
    ).toHaveClass("is-now");

    await takePhoto(
      within(card).getByRole("button", { name: "Photograph signed consent form of P000002" }),
      "Signed consent form of P000002",
    );
    expect(await screen.findByText("Signed consent form of P000002 saved.")).toBeInTheDocument();
    await takePhoto(
      within(card).getByRole("button", { name: "Photograph address proof of P000002" }),
      "Address proof of P000002",
    );
    expect(await screen.findByText("Address proof of P000002 saved.")).toBeInTheDocument();
    // All four are saved: the card goes and the recorder opens.
    expect(screen.queryByRole("region", { name: "Photos before recording" })).toBeNull();
    expect(screen.getByRole("link", { name: "Open the recorder" })).toHaveAttribute(
      "href",
      "/tasks/t1/record",
    );
    const posted = calls.filter((c) => c.method === "POST").map((c) => c.path);
    expect(posted).toEqual([
      "/api/v1/projects/p1/participants/b1/documents/consent-form",
      "/api/v1/projects/p1/participants/b1/documents/address-proof",
    ]);
  });

  it("lets the QC Executive see where the photos stand without taking any", async () => {
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    fakeApi(
      signedInAs(["tasks.view", "audio_qc.review"], {
        ...worldHandlers(),
        "GET /api/v1/tasks/t1": () => [
          200,
          photoTask({
            is_moderator: false,
            can_assign: false,
            can_reassign: false,
            participant_a: {
              ...photoTask().participant_a,
              can_upload_consent_form: false,
              can_upload_address_proof: false,
            },
            participant_b: {
              ...photoTask().participant_b,
              can_upload_consent_form: false,
              can_upload_address_proof: false,
            },
          }),
        ],
        "POST /api/v1/projects/p1/participants/a1/documents/d1/url": () => [
          200,
          { url: "https://storage.example/d1", expires_in: 300 },
        ],
      }),
    );
    renderAt("/tasks/t1");
    const forms = await screen.findByRole("region", { name: "Participants" }, { timeout: 5000 });
    expect(within(forms).queryByRole("button", { name: /^Photograph/ })).toBeNull();
    await userEvent.click(
      within(forms).getByRole("button", { name: /: view the signed consent form of P000001$/ }),
    );
    expect(await within(forms).findByText(/opened in a new tab/)).toBeInTheDocument();
    const card = screen.getByRole("region", { name: "Photos before recording" });
    expect(within(card).queryByRole("button", { name: /^Photograph/ })).toBeNull();
    expect(within(card).getAllByText("The moderator takes it at the session.")).toHaveLength(2);
  });
});
