package org.srisathyasaibhajans.exporter

import android.app.Activity
import android.app.DatePickerDialog
import android.content.Intent
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteException
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.os.Build
import android.view.Gravity
import android.view.ViewGroup
import android.view.WindowInsets
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.OutputStreamWriter
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

private const val REQUEST_DATABASE = 1
private const val REQUEST_EXPORT = 2

private data class Bhajan(
    val id: Long,
    val title: String,
    val deity: String,
    val tags: String,
    val firstLine: String
) {
    val searchableText = "$title $deity $tags $firstLine".lowercase(Locale.ROOT)
}

class MainActivity : Activity() {
    private val date = Calendar.getInstance()
    private val allSongs = mutableListOf<Bhajan>()
    private val selectedSongs = mutableListOf<Bhajan>()
    private var results = emptyList<Bhajan>()
    private var database: SQLiteDatabase? = null
    private var databaseFile: File? = null
    private var pendingExport = ""

    private lateinit var status: TextView
    private lateinit var databaseButton: Button
    private lateinit var dateButton: Button
    private lateinit var searchInput: EditText
    private lateinit var resultsList: ListView
    private lateinit var selectedList: LinearLayout
    private lateinit var thoughtCheckbox: CheckBox
    private lateinit var thoughtInput: EditText
    private lateinit var exportButton: Button
    private lateinit var resultsAdapter: ArrayAdapter<String>

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        buildScreen()
        updateDateButton()
        updateControls()
    }

    override fun onDestroy() {
        database?.close()
        database = null
        super.onDestroy()
    }

    @Suppress("DEPRECATION")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != RESULT_OK) return
        val uri = data?.data ?: return
        when (requestCode) {
            REQUEST_DATABASE -> importDatabase(uri)
            REQUEST_EXPORT -> writeExport(uri)
        }
    }

    private fun buildScreen() {
        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.rgb(250, 247, 241))
        }
        val scroll = ScrollView(this)
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(20), dp(20), dp(28))
        }
        scroll.addView(content)
        page.addView(scroll, LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f
        ))
        if (Build.VERSION.SDK_INT >= 35) {
            page.setOnApplyWindowInsetsListener { view, insets ->
                val bars = insets.getInsets(WindowInsets.Type.systemBars())
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                insets
            }
        }

        content.addView(text("Bhajan Session Exporter", 25f, Color.rgb(93, 50, 29), true))
        content.addView(text(
            "Create a session JSON file that can be imported by the bhajan slideshow app.",
            15f,
            Color.DKGRAY
        ), verticalSpace(12))

        databaseButton = button("Choose bhajans.db").also { button ->
            button.setOnClickListener { chooseDatabase() }
        }
        content.addView(databaseButton, verticalSpace(8))
        content.addView(text(
            "Select the same bhajans.db used by the slideshow app.",
            13f,
            Color.DKGRAY
        ), verticalSpace(16))

        content.addView(text("Session date", 17f, Color.BLACK, true))
        dateButton = button("")
        dateButton.setOnClickListener { chooseDate() }
        content.addView(dateButton, verticalSpace(16))

        content.addView(text("Find bhajans", 17f, Color.BLACK, true))
        searchInput = EditText(this).apply {
            hint = "Search title, deity, tags, or first line"
            setSingleLine(true)
            isEnabled = false
        }
        content.addView(searchInput, verticalSpace(8))

        resultsAdapter = ArrayAdapter(this, android.R.layout.simple_list_item_1, mutableListOf())
        resultsList = ListView(this).apply {
            adapter = resultsAdapter
            isEnabled = false
            setOnItemClickListener { _, _, position, _ ->
                if (position in results.indices) addSong(results[position])
            }
        }
        content.addView(resultsList, LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, dp(220)
        ))

        content.addView(text("Session lineup", 17f, Color.BLACK, true), verticalSpace(16))
        selectedList = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        content.addView(selectedList)

        thoughtCheckbox = CheckBox(this).apply {
            text = "Include Thought for the Day"
            setTextColor(Color.BLACK)
        }
        content.addView(thoughtCheckbox, verticalSpace(12))
        thoughtInput = EditText(this).apply {
            hint = "Thought for the Day"
            minLines = 2
            gravity = Gravity.TOP or Gravity.START
            isEnabled = false
        }
        thoughtCheckbox.setOnCheckedChangeListener { _, checked ->
            thoughtInput.isEnabled = checked
            if (checked) thoughtInput.requestFocus()
        }
        content.addView(thoughtInput, verticalSpace(16))

        exportButton = button("Save session JSON")
        exportButton.setOnClickListener { prepareExport() }
        content.addView(exportButton, verticalSpace(12))

        status = text("Choose the database to get started.", 14f, Color.rgb(93, 50, 29))
        content.addView(status, verticalSpace(12))
        setContentView(page)

        searchInput.addTextChangedListener(SimpleTextWatcher {
            showSearchResults(searchInput.text.toString())
        })
    }

    @Suppress("DEPRECATION")
    private fun chooseDatabase() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
        }
        startActivityForResult(intent, REQUEST_DATABASE)
    }

    private fun importDatabase(uri: Uri) {
        val importedFile = File(cacheDir, "bhajans-import-${System.currentTimeMillis()}.db")
        try {
            val input = contentResolver.openInputStream(uri)
                ?: throw IOException("The selected file could not be opened.")
            input.use { source ->
                importedFile.outputStream().use { destination -> source.copyTo(destination) }
            }

            val newDatabase = SQLiteDatabase.openDatabase(
                importedFile.absolutePath, null, SQLiteDatabase.OPEN_READONLY
            )
            var databaseAccepted = false
            try {
                val columns = newDatabase.rawQuery("PRAGMA table_info(songs)", null).use { cursor ->
                    buildSet {
                        val nameColumn = cursor.getColumnIndexOrThrow("name")
                        while (cursor.moveToNext()) add(cursor.getString(nameColumn))
                    }
                }
                val requiredColumns = setOf("id", "title", "deity", "tags", "lyrics")
                if (!columns.containsAll(requiredColumns)) {
                    throw IOException("The selected database does not have the expected songs table.")
                }

                val loadedSongs = mutableListOf<Bhajan>()
                newDatabase.rawQuery(
                    "SELECT id, title, deity, tags, lyrics FROM songs ORDER BY LOWER(title), id",
                    null
                ).use { cursor ->
                    while (cursor.moveToNext()) {
                        val id = cursor.getLong(0)
                        if (id <= 0L) continue
                        val title = cursor.getString(1).orEmpty()
                        if (title.isBlank()) continue
                        loadedSongs.add(Bhajan(
                            id = id,
                            title = title,
                            deity = cursor.getString(2).orEmpty(),
                            tags = cursor.getString(3).orEmpty(),
                            firstLine = firstSongLine(cursor.getString(4))
                        ))
                    }
                }
                if (loadedSongs.isEmpty()) throw IOException("No bhajans were found in the selected database.")

                val previousDatabase = database
                val previousFile = databaseFile
                allSongs.clear()
                allSongs.addAll(loadedSongs)
                selectedSongs.clear()
                renderSelectedSongs()
                searchInput.isEnabled = true
                resultsList.isEnabled = true
                databaseButton.text = "Choose a different database"
                showSearchResults(searchInput.text.toString())
                database = newDatabase
                databaseFile = importedFile
                updateControls()
                setStatus("Loaded ${loadedSongs.size} bhajans.")
                previousDatabase?.close()
                if (previousFile != null && previousFile != importedFile) previousFile.delete()
                databaseAccepted = true
            } finally {
                if (!databaseAccepted) newDatabase.close()
            }
        } catch (error: IOException) {
            importedFile.delete()
            setStatus("Could not read the selected database: ${error.message}")
        } catch (error: SQLiteException) {
            importedFile.delete()
            setStatus("Could not read the selected database: ${error.message}")
        } catch (error: SecurityException) {
            importedFile.delete()
            setStatus("Permission to read the selected database was denied.")
        } catch (error: IllegalArgumentException) {
            importedFile.delete()
            setStatus("The selected file is not a valid bhajans database.")
        }
    }

    private fun showSearchResults(query: String) {
        val needle = query.trim().lowercase(Locale.ROOT)
        results = if (needle.isEmpty()) {
            allSongs.take(100)
        } else {
            allSongs.asSequence()
                .filter { it.searchableText.contains(needle) }
                .take(100)
                .toList()
        }
        resultsAdapter.clear()
        resultsAdapter.addAll(results.map { song ->
            if (song.deity.isBlank()) song.title else "${song.title} · ${song.deity}"
        })
        resultsAdapter.notifyDataSetChanged()
    }

    private fun addSong(song: Bhajan) {
        selectedSongs.add(song)
        renderSelectedSongs()
        updateControls()
        setStatus("Added ${song.title}.")
    }

    private fun renderSelectedSongs() {
        selectedList.removeAllViews()
        selectedSongs.forEachIndexed { index, song ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(0, dp(4), 0, dp(4))
            }
            val details = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
            details.addView(text("${index + 1}. ${song.title}", 15f, Color.BLACK, true))
            if (song.firstLine.isNotBlank()) {
                details.addView(text(song.firstLine, 13f, Color.DKGRAY))
            }
            row.addView(details, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            row.addView(button("Up").apply {
                isEnabled = index > 0
                setOnClickListener { moveSong(index, -1) }
            })
            row.addView(button("Down").apply {
                isEnabled = index < selectedSongs.lastIndex
                setOnClickListener { moveSong(index, 1) }
            })
            row.addView(button("Remove").apply {
                setOnClickListener { removeSong(index) }
            })
            selectedList.addView(row)
        }
        if (selectedSongs.isEmpty()) {
            selectedList.addView(text("No bhajans added yet.", 14f, Color.DKGRAY))
        }
    }

    private fun moveSong(index: Int, offset: Int) {
        val destination = index + offset
        if (destination !in selectedSongs.indices) return
        val song = selectedSongs.removeAt(index)
        selectedSongs.add(destination, song)
        renderSelectedSongs()
    }

    private fun removeSong(index: Int) {
        if (index !in selectedSongs.indices) return
        selectedSongs.removeAt(index)
        renderSelectedSongs()
        updateControls()
    }

    private fun chooseDate() {
        DatePickerDialog(
            this,
            { _, year, month, day ->
                date.set(year, month, day)
                updateDateButton()
            },
            date.get(Calendar.YEAR),
            date.get(Calendar.MONTH),
            date.get(Calendar.DAY_OF_MONTH)
        ).apply {
            datePicker.minDate = Calendar.getInstance().apply {
                set(Calendar.HOUR_OF_DAY, 0)
                set(Calendar.MINUTE, 0)
                set(Calendar.SECOND, 0)
                set(Calendar.MILLISECOND, 0)
            }.timeInMillis
        }.show()
    }

    private fun updateDateButton() {
        dateButton.text = "Choose date · ${SimpleDateFormat("dd-MM-yyyy", Locale.ROOT).format(date.time)}"
    }

    @Suppress("DEPRECATION")
    private fun prepareExport() {
        if (database == null) {
            setStatus("Choose a bhajans database first.")
            return
        }
        if (selectedSongs.isEmpty()) {
            setStatus("Add at least one bhajan to the session.")
            return
        }
        val includeThought = thoughtCheckbox.isChecked
        val thought = thoughtInput.text.toString()
        if (includeThought && thought.isBlank()) {
            setStatus("Enter the Thought for the Day or turn off its checkbox.")
            return
        }

        val isoDate = SimpleDateFormat("yyyy-MM-dd", Locale.ROOT).format(date.time)
        val songJson = JSONArray()
        selectedSongs.forEach { song ->
            songJson.put(JSONObject()
                .put("id", song.id)
                .put("title", song.title)
                .put("first_line", song.firstLine))
        }
        pendingExport = JSONObject()
            .put("format", "bhajan-session")
            .put("version", 1)
            .put("session_date", isoDate)
            .put("date_label", SimpleDateFormat("dd-MM-yyyy", Locale.ROOT).format(date.time))
            .put("raw_lines", selectedSongs.joinToString("\n") { "ID: ${it.id}" })
            .put("include_thought", includeThought)
            .put("thought_text", thought)
            .put("songs", songJson)
            .toString(2)

        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/json"
            putExtra(Intent.EXTRA_TITLE, "bhajan-session-$isoDate.json")
        }
        startActivityForResult(intent, REQUEST_EXPORT)
    }

    private fun writeExport(uri: Uri) {
        try {
            val output = contentResolver.openOutputStream(uri, "wt")
                ?: throw IOException("The selected destination could not be opened.")
            OutputStreamWriter(output, Charsets.UTF_8).use { writer ->
                writer.write(pendingExport)
                writer.write("\n")
            }
            setStatus("Session JSON saved.")
            Toast.makeText(this, "Session JSON saved", Toast.LENGTH_SHORT).show()
        } catch (error: IOException) {
            setStatus("Could not save the JSON file: ${error.message}")
        } catch (error: SecurityException) {
            setStatus("Permission to write the JSON file was denied.")
        }
    }

    private fun updateControls() {
        exportButton.isEnabled = database != null && selectedSongs.isNotEmpty()
    }

    private fun setStatus(message: String) {
        status.text = message
    }

    private fun text(
        value: String,
        size: Float,
        color: Int,
        bold: Boolean = false
    ) = TextView(this).apply {
        text = value
        textSize = size
        setTextColor(color)
        if (bold) setTypeface(typeface, android.graphics.Typeface.BOLD)
    }

    private fun button(label: String) = Button(this).apply {
        text = label
        isAllCaps = false
    }

    private fun verticalSpace(bottom: Int) = LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT,
        ViewGroup.LayoutParams.WRAP_CONTENT
    ).apply {
        bottomMargin = dp(bottom)
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun firstSongLine(lyrics: String?): String {
        val header = Regex("^(lyrics|bhajan|song)\\s*[:\\-–—]?$", RegexOption.IGNORE_CASE)
        return lyrics.orEmpty()
            .replace("\r\n", "\n")
            .split('\n')
            .asSequence()
            .map(String::trim)
            .firstOrNull { it.isNotEmpty() && !header.matches(it) }
            .orEmpty()
    }
}

private class SimpleTextWatcher(private val onChange: () -> Unit) :
    android.text.TextWatcher {
    override fun beforeTextChanged(text: CharSequence?, start: Int, count: Int, after: Int) = Unit
    override fun onTextChanged(text: CharSequence?, start: Int, before: Int, count: Int) = onChange()
    override fun afterTextChanged(text: android.text.Editable?) = Unit
}
