# User Guide: Create and Present a Bhajan Session

Om Sri Sai Ram

The [standalone HTML version](user-guide.html) can be opened directly in a browser. When the app server is running, it is also available at [http://localhost:8000/guide](http://localhost:8000/guide). The guide works offline; bhajan search and presentation still require the app server.

> **Android app:** The Android app is a session exporter. It can create a compatible JSON session file from a copy of `bhajans.db` on the device, but it does not present the slideshow. Transfer the exported JSON to the computer running the slideshow app and use **Import JSON**. See [android/README.md](android/README.md) for details.

## Common Instructions for setting up the Database path
Set an environment variable (`BHAJANS_DB_PATH`) pointing it to the `bhajans.db` file before you proceed to the instuctions below.

## Running with the server binary

Use this option if you downloaded a standalone executable from a GitHub release. A standalone binary does not require Python to be installed.

1. Download `SriSathyaSaiBhajansSlidesServer.exe` for Windows or `SriSathyaSaiBhajansSlidesServer` for Linux from the latest [GitHub release](https://github.com/shyamkumar-s/srisathyasaibhajans-slideshow/releases).
2. Put the binary in a folder on your computer.
3. Start it:
   - **Windows:** Double-click the `.exe` file, or open PowerShell in the folder and run `.\SriSathyaSaiBhajansSlidesServer.exe`.
   - **Linux:** Open a terminal in the folder and run `chmod +x ./SriSathyaSaiBhajansSlidesServer && ./SriSathyaSaiBhajansSlidesServer`.
4. In a browser, open [http://localhost:8000](http://localhost:8000).
5. Keep the server window open while using the app. To stop the server, close the window or press `Ctrl+C` in the terminal.

## Running from source code

Use this option if you downloaded or cloned the source code. The session page needs the local server because searches and lyrics are loaded from the bhajan database. The server requires Python 3.12 or newer.

1. Open PowerShell in the Bhajans App folder.
2. Create and activate a virtual environment, install the dependencies, and start the server:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   .\.venv\Scripts\python.exe server.py
   ```

   If you have activated the project's virtual environment, you can instead run `python server.py`.
3. In a browser, open [http://localhost:8000](http://localhost:8000).
4. Keep the PowerShell window open while using the app. To stop the server, focus that window and press `Ctrl+C`.

## Find bhajans and build the list

1. In **Search & Add to Today's Bhajan List**, enter a bhajan title, a word or phrase from its lyrics, or another relevant search term, then select **Search** or press `Enter`.
2. Choose a search mode if needed:
   - **Combined** ranks results using text similarity and fuzzy title/deity matching. This is the default and a good starting point.
   - **TF-IDF** uses text similarity across the bhajan's indexed text.
   - **Fuzzy** focuses on approximate title and deity matches.
3. Review the result title, deity, tags, and score. Select a result or its **Add** button to append it to the session list. Turn on **Show IDs** to display database IDs alongside search results.
4. Repeat searches and add bhajans in the order you want them presented. Search results are limited in height; scroll within the results area to see more.
5. In **Enter Today's Bhajan List**, check the preview below the text box. Each line should resolve to the intended bhajan. A short lyrics excerpt, deity, and ID appear for matches; unresolved lines are marked **not found**.
6. You can also type or edit the list directly, one bhajan per line. Use a title or enough identifying words, or enter a database ID such as `ID: 2878`. Correct or remove lines marked **not found**. The session can start when at least one bhajan is matched.
7. Optionally select **Include a Thought for the Day slide** and enter the thought. It will appear after the bhajans in the presentation.
8. Select **Begin Bhajan Session** to prepare and display the slides.

## Add a bhajan that is missing

1. Select **Add Manually** to open the **Add new bhajan** form.
2. Enter a title and lyrics; both are required. Deity and comma-separated tags are optional.
3. Select **Save**. This adds the bhajan to the library database; it does not automatically add it to the current session.
4. Search for the new title or add its ID to the session list, confirm it appears in the preview, and then begin the session.

## Present the session

- Use **Prev** and **Next**, or the left/right navigation arrows, to move between slides. The slide counter shows your position in the session.
- Click a song dot to jump directly to that slide.
- Keyboard shortcuts: `Right Arrow`, `Down Arrow` or `Space` for next; `Left Arrow` or `Up Arrow` for previous; `F` for fullscreen; `Esc` to exit the presentation.
- Select **Fullscreen** to enter or leave fullscreen mode.
- Select **Exit** to return to the session creation page. The current list remains in the page until it is refreshed or closed.

## Saving, scheduling, and transferring sessions

1. Build and verify the bhajan list, choose a **Session date**, and select **Save session**. Saved sessions remain in the app's database after the page is refreshed or the server is restarted.
2. Select **Load** beside a saved session to reopen and edit it, including its Thought for the Day text. Select **Save session** again to update the loaded session. **Delete** removes it.
3. Select **Export** to download a JSON file, or **Import JSON** to bring a saved session into another app instance.
4. The export includes each song's database ID, title, and first lyric line, along with any Thought for the Day text. Database IDs may differ between instances. After importing, compare the first-line references, edit the ID fields to match the receiving database, select **Apply ID corrections**, and save the session. Any unmatched IDs are shown in the preview so they can be corrected before presenting.

The session export file is JSON and can also be inspected or edited with a text editor. Do not confuse **Save session** with **Add Manually**: the latter adds a bhajan to the song library.

## Troubleshooting

- If the page opens but search or preview does not work, check that the server is still running in PowerShell and reload `http://localhost:8000`.
- If a line is not found, try the full title, a distinctive lyric phrase, or the song's database ID.
- If an image is unavailable for a deity, the lyrics and slide navigation can still be used; deity images depend on the app's available image library.

Jai Sai Ram
