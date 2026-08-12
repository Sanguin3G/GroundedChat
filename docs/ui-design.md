# UI design

## Identity

GroundedChat is a modern AI workbench with old-school software craftsmanship:
deliberate controls, readable output, and visible processing metadata.

## Structure

The desktop workspace has three panes:

- left: GroundedChat identity, New Chat, conversations, and isolated knowledge bases;
- center: conversation history, citations, Process panels, and the anchored composer;
- right: Run Settings, generation/thinking/source/strategy controls, theme choice,
  and retrieval capability status.

The center pane is dominant. The right pane collapses first on narrow screens,
then the left navigation reduces to a compact header.

## Visual language

The stock look is dark warm charcoal with cream text and restrained coral
accents. Light and system themes are available as local viewing options; dark
remains the intended project identity.

Major concepts use a small original object-like SVG family with quiet
dimensional gradients. Utility actions use simple line icons. Controls may
have tiny top highlights, low-amplitude gradients, soft shadows, and clear
pressed states.

Avoid generic SaaS card walls, blue-purple AI gradients, glassmorphism,
pixel-art retro styling, emoji product icons, copied proprietary assets, and
huge radii on every element.

## Components

Sidebar, conversation document, composer, model selector, Process panel,
settings panel, attachment chips, and empty/error states are the primary
components. The Process component is intentionally extensible for future
retrieval and verification metadata.

Run Settings is the only editable run-configuration location. With a selected
knowledge base, the composer shows a read-only summary such as `Flash-Lite ·
High · MacroSoft Vietnam · Balanced`. `None — General Gemini` means RAG is off:
mode and Explore are not active, and no embedding or retrieval occurs.
Selecting one knowledge base means retrieval is isolated to that base; it never
silently falls back to general model knowledge.

Grounded answers keep citations subordinate to the answer and expose selected
source excerpts in Process. Weak evidence produces a visible abstention and
shows that generation was skipped. Knowledge-base rows use the existing
tactile workbench language rather than a dashboard/card wall.

## Day 2.5 knowledge hierarchy

Knowledge Source is the top-level switch. `None — General Gemini` means RAG
off: no mode, Explore behavior, embedding, retrieval, or knowledge citations.
A selected KnowledgeBase exposes Balanced, Strict, or Hybrid. Balanced is the
default, Strict disables Explore, and Hybrid separates general-domain context
from evidence-backed fictional company facts. The composer summary describes
the effective Send path rather than inactive settings.

Grounded empty chats may show cached Gemini-generated Knowledge exploration
questions. Clicking one populates the composer without auto-sending and never
overwrites an existing draft. Explore-next questions use one restrained row
above the composer rather than a suggestion-card wall. Conversation renames
are inline and custom titles are protected from automatic first-message names.
Knowledge-base selection and accordion expansion are separate concepts; the
accordion is transient Alpine/sessionStorage state and never changes retrieval
selection.

## Interaction behavior

- The outer workbench stays mounted during normal HTMX updates.
- Smart Latest reveals a newly completed response when the user is near the
  latest message without forcibly interrupting older-content reading.
- Jump to latest appears when the message viewport is meaningfully above the
  bottom. Reduced-motion users receive immediate rather than animated scroll.
- Settings, copy, theme, and Process interactions preserve the conversation
  viewport. Process details use native disclosures, with message-scoped local
  persistence and a chevron driven by the actual open state.
- Run Settings uses an explicit, distinguished Save settings button. The
  button is disabled until a control differs from the last saved snapshot;
  changing controls and leaving them with blur never triggers a request by
  itself. At medium widths it is reachable through a right-side drawer.
- Conversations and Knowledge are independently collapsible and open by default;
  each long list scrolls inside its own bounded region, while closing one
  section reallocates space to the other so the sidebar footer stays visible.
- Composer drafts are kept per conversation in session storage and cleared
  only after a successful Send. Attachment files are not serialized locally.
- Loading/error feedback is inline and restrained; important errors are not
  communicated only through transient notifications.
- Conversation rows expose a compact Alpine action menu for Pin, Archive,
  Restore, and Delete. Pinning keeps a chat in the active list above normal
  chats. Archive is reversible and appears in a collapsed Archived section;
  Delete is permanent only after confirmation.
