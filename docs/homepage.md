Create an initial “home” state for Alpha Agents that functions like Claude’s homepage: a centered greeting header + primary chatbox + a row of 5 suggestion tiles that expand into prompt suggestions and support “hover-to-preview” text in the chatbox.

1. Layout (home state)

Header (top center):
“Welcome to Alpha Agents”

Primary chatbox (center):
Single large input area

Placeholder text: “How can I help you today?”

Suggestion tiles (below chatbox):

3 pill/box buttons in a single row

Tile labels:
Data Explorer
Strategy Backtest
Advanced Analysis

2. Tile → dropdown interaction
   Click on a tile opens a dropdown panel anchored beneath that tile.
   Dropdown contains suggested prompts (4) relevant to that tile.

Only one dropdown open at a time.

Clicking outside, pressing Esc, or clicking the tile again or the X at the top right closes it.

3. Hover-to-preview behavior (key detail you described)

When the dropdown is open:
Hovering any suggested prompt item triggers a preview mode in the chatbox:
The chatbox placeholder is replaced with the hovered suggestion text (as a “ghost preview”).
The preview is not actually typed (i.e., doesn’t become user input yet).

The preview disappears when hover leaves the list and reverts to:
default placeholder (“How can I help you today?”) if the user hasn’t typed anything, or
the user’s current draft if they already typed.

Clicking a suggested prompt item:
Sets the chat input value to that full prompt (now real text, editable).
Begin processing it

4. Keyboard + accessibility equivalents
   Since hover doesn’t exist on keyboard/touch:

Arrow keys move focus through dropdown items.

The focused item triggers the same “preview mode” as hover.

Enter selects the focused prompt and fills the chat input.

Esc closes dropdown and returns focus to the tile.

6. Suggested prompts content (per tile)

Data Explorer
Recent AAPL analysis (Chat Placeholder: Have a look at AAPL dataset and analyze its recent performance)
Explore US tech sector (Chat Placeholder: Show me US tech sector from 2010 to 2015)
Top performers analysis (Chat Placeholder: Identify the top 10 S&P 500 performers over the past 5 years and analyze their risk profile.
Strategy Backtest

1. Moving average crossover
   Placeholder: Backtest a 50/200-day moving average crossover on AAPL from 2015 to 2024 with 0.1% transaction costs.

2. RSI mean reversion
   Placeholder: Buy S&P 500 stocks when RSI(2) drops below 10 and exit when above 60. Test from 2010 to 2024.

3. 52-week breakout
   Placeholder: Backtest a 52-week breakout strategy on S&P 500 stocks with a 10% stop loss from 2010 to 2024.

Advanced Analysis

1. Performance attribution
   Placeholder: Decompose this strategy’s returns into market beta, sector exposure, and stock selection effects.

2. Drawdown diagnosis
   Placeholder: Analyze the largest drawdowns and explain what market conditions caused them.

3. Parameter sensitivity
   Placeholder: Test how sensitive performance is to moving average window changes from 20–250 days.

7) State transition after first send

Once the user hits Enter/Send, the UI transitions from home state to current 3 panel state:

8. Edge cases / rules

If user is typing, hover-preview must not overwrite their draft.

If dropdown open and user clicks inside the chat input, dropdown closes.

Debounce preview updates slightly (e.g., 50–100ms) to avoid flicker when moving mouse.
