// The in-app guide (D-197): docs/USER_GUIDE.md, the one text written for the people who use the
// platform, shown by role. The page reads the copy in public/guide/ when it opens (npm run
// guide:sync keeps it the same as the docs, a test checks), so a change to the guide reaches the
// app without a change here. A tab per role the person may read (in the address, ?role=), a search
// that keeps the parts holding every word, the contents beside the text (folded on a phone), and a
// link to try the role's work on the Practice page.
import { useMemo, useState, useSyncExternalStore } from "react";
import { Link, useSearchParams } from "react-router";

import { useAuth } from "../../auth/AuthContext";
import { Button } from "../../components/form/Button";
import { TextField } from "../../components/form/TextField";
import { Icon } from "../../components/Icon";
import { PageHeader } from "../../components/PageHeader";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { useResource } from "../../hooks/useResource";
import { MarkdownBlocks, parseMarkdown } from "./markdown";
import {
  defaultGuideRole,
  guideRolesFor,
  PRACTICE_ROLES,
  roleLabel,
  splitGuide,
  viewGuide,
  type Guide,
  type ShownSection,
} from "./sections";
import "./guide.css";

export const GUIDE_URL = "/guide/user-guide.md";

async function loadGuide(): Promise<string> {
  const response = await fetch(GUIDE_URL, { headers: { Accept: "text/markdown, text/plain" } });
  // A missing file must not show the application's own page as the guide.
  const type = response.headers.get("content-type") ?? "";
  if (!response.ok || type.includes("text/html")) {
    throw new Error(`The guide could not be loaded (${response.status}).`);
  }
  return response.text();
}

/** On a wide screen the contents stay open beside the text; on a phone they fold. */
const WIDE = "(min-width: 901px)";
function watchWidth(onChange: () => void) {
  if (typeof window.matchMedia !== "function") return () => undefined;
  const query = window.matchMedia(WIDE);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}
const isWide = () => typeof window.matchMedia === "function" && window.matchMedia(WIDE).matches;

function Contents({ sections }: { sections: readonly ShownSection[] }) {
  const wide = useSyncExternalStore(watchWidth, isWide, () => true);
  const [open, setOpen] = useState(false);
  return (
    <details
      className="guide__toc"
      open={wide || open}
      onToggle={(e) => {
        if (!wide) setOpen(e.currentTarget.open);
      }}
    >
      <summary>Contents</summary>
      <nav aria-label="Contents">
        <ol>
          {sections.map((s) => (
            <li key={s.heading.id}>
              <a href={`#${s.heading.id}`} onClick={() => setOpen(false)}>
                {s.heading.text}
              </a>
              {s.subsections.length > 0 ? (
                <ol>
                  {s.subsections.map((sub) => (
                    <li key={sub.heading.id}>
                      <a href={`#${sub.heading.id}`} onClick={() => setOpen(false)}>
                        {sub.heading.text}
                      </a>
                    </li>
                  ))}
                </ol>
              ) : null}
            </li>
          ))}
        </ol>
      </nav>
    </details>
  );
}

function GuideBody({ guide, userRoles }: { guide: Guide; userRoles: readonly string[] }) {
  const [params] = useSearchParams();
  const [search, setSearch] = useState("");
  const choices = guideRolesFor(userRoles);
  // A role in the address that this person may not read is ignored.
  const role = choices.find((r) => r === params.get("role")) ?? defaultGuideRole(userRoles);
  // Cheap: the parts' words are read once, with the guide.
  const view = viewGuide(guide, role, search);
  const searching = search.trim() !== "";

  return (
    <>
      {choices.length > 1 ? (
        <nav className="tabs guide__roles" aria-label="Guide for">
          {choices.map((r) => (
            <Link
              key={r}
              to={{ search: `?role=${r}` }}
              replace
              className="tabs__link"
              aria-current={r === role ? "page" : undefined}
            >
              {roleLabel(r)}
            </Link>
          ))}
        </nav>
      ) : null}

      <div>
        <div className="guide__tools">
          <div className="guide__find" role="search">
            <TextField
              label="Find in guide"
              type="search"
              autoComplete="off"
              placeholder="For example: consent form"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          {role && PRACTICE_ROLES.includes(role) ? (
            <Link className="button button--primary" to={`/practice?role=${role}`}>
              <Icon name="play" size={16} />
              Try it in Practice
            </Link>
          ) : null}
        </div>
        <p className="guide__count" role="status">
          {searching && view.parts > 0
            ? `${view.parts} ${view.parts === 1 ? "section matches" : "sections match"}.`
            : ""}
        </p>
      </div>

      {view.parts === 0 ? (
        <EmptyState
          title="No section matches"
          message={
            searching
              ? "No part of this guide has every word you typed. Try fewer or other words."
              : "This guide has nothing for this role yet."
          }
          action={
            searching ? (
              <Button variant="secondary" icon="filterX" onClick={() => setSearch("")}>
                Clear the search
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="guide__layout">
          <Contents sections={view.sections} />
          <article
            className="guide__text guide-md"
            aria-label={role ? `Guide for the ${roleLabel(role)}` : "Guide"}
          >
            {view.intro ? (
              <div className="guide__intro">
                <MarkdownBlocks blocks={guide.intro} />
              </div>
            ) : null}
            {view.sections.map((s) => (
              <section key={s.heading.id} className="guide__section">
                <MarkdownBlocks blocks={[s.heading, ...s.blocks]} />
                {s.subsections.map((sub) => (
                  <section key={sub.heading.id} className="guide__sub">
                    <MarkdownBlocks blocks={[sub.heading, ...sub.blocks]} />
                  </section>
                ))}
              </section>
            ))}
          </article>
        </div>
      )}
    </>
  );
}

export function GuidePage() {
  const { user } = useAuth();
  const { state, reload } = useResource(loadGuide, []);
  const text = state.status === "loaded" ? state.data : null;
  const guide = useMemo(
    () => (text === null ? null : splitGuide(parseMarkdown(text, { idPrefix: "guide-" }))),
    [text],
  );
  return (
    // Not "guide-...": the guide's own heading ids start so.
    <section aria-labelledby="userguide-title" className="stack guide">
      <PageHeader id="userguide-title" title="Guide" lead="How to use the platform in your role." />
      {state.status === "failed" ? (
        <ErrorState
          title="The guide could not be loaded"
          message="Check the connection, then try again."
          onRetry={reload}
        />
      ) : guide && user ? (
        <GuideBody guide={guide} userRoles={user.roles} />
      ) : (
        <LoadingState label="Loading the guide" />
      )}
    </section>
  );
}
