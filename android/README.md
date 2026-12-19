# Bhajan Session Exporter for Android

This native Android app creates a session JSON file compatible with the
slideshow app's **Import JSON** action.

## Use

1. Open the app and choose the `bhajans.db` file from the device using the
   Android file picker. The database must contain the `songs` table with
   `id`, `title`, `deity`, `tags`, and `lyrics` columns.
2. Choose the session date, search for bhajans, and tap results to add them.
   The lineup order is preserved in the exported file; use **Up** and **Down**
   to arrange it.
3. Optionally add a Thought for the Day, then select **Save session JSON** and
   choose where to save the file.
4. Transfer the JSON file to the computer running the slideshow app and use
   **Import JSON**.

The app reads the selected database without changing it. The exported JSON
contains the slideshow import fields (`session_date`, `songs`, `include_thought`,
and `thought_text`) and the same `bhajan-session` format/version metadata as a
web export.

## Build

Open this `android` directory in Android Studio and build/run the `app`
configuration. The project uses Android Gradle Plugin 8.7.3, Kotlin 2.0.21,
and requires JDK 17 and Android SDK 35.
