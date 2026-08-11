# UI design

## Identity

GroundedChat is a modern AI workbench with old-school software craftsmanship:
deliberate controls, readable output, and visible processing metadata.

## Structure

The desktop workspace has three panes:

- left: GroundedChat identity, New Chat, conversations, and a Day 2 knowledge placeholder;
- center: conversation history, Process panels, and the anchored composer;
- right: Run Settings, model/thinking controls, theme choice, and capability status.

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

## Interaction behavior

- The outer workbench stays mounted during normal HTMX updates.
- Smart Latest reveals a newly completed response when the user is near the
  latest message without forcibly interrupting older-content reading.
- Jump to latest appears when the message viewport is meaningfully above the
  bottom. Reduced-motion users receive immediate rather than animated scroll.
- Settings, copy, theme, and Process interactions preserve the conversation
  viewport. Process expansion is local Alpine state.
- Composer drafts are kept per conversation in session storage and cleared
  only after a successful Send. Attachment files are not serialized locally.
- Loading/error feedback is inline and restrained; important errors are not
  communicated only through transient notifications.
