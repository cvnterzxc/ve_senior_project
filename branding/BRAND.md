# Provena — brand basics

**Name.** From *provenance*: the documented history of who has owned a work of art.
That is the core promise of the platform: every asset has exactly one owner, and
every change of ownership is recorded.

**Tagline.** *Every piece has a past.*

## The mark

![mark](provena-mark.svg)

The letter **P** drawn as an ownership timeline:

- the **stem** is the asset's history, read top to bottom;
- the **lavender nodes** are previous owners (entries in `ownership_history`);
- the **amber node** at the bottom is the current owner — and doubles as a token/coin.

Keep at least 25% of the mark's width as clear space around it. Minimum size: 16 px.

## Colours

| Token        | Hex       | Use                                      |
|--------------|-----------|------------------------------------------|
| Ink          | `#1B1F3B` | Primary text, logo tile, dark surfaces   |
| Paper        | `#F7F6FB` | Page background (light mode)             |
| Mist         | `#E8E6F7` | Logo letterform, text on dark surfaces   |
| Lavender     | `#8B85FF` | History, links, secondary accents        |
| Token Amber  | `#F5B841` | Token balances, prices, primary actions  |
| Danger       | `#E5484D` | Errors, rejected/duplicate uploads       |

## Type

- UI and headings: **Inter** (fallback: Segoe UI, system-ui).
- Numbers (balances, hashes): **JetBrains Mono** — hashes and amounts should look like data.

## Files

- `provena-mark.svg` — square mark (app icon, favicon, avatar).
- `provena-wordmark.svg` — mark + name (README, landing page, slides).
