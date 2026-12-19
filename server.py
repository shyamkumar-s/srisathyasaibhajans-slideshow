from flask import Flask, request, jsonify, send_from_directory
import threading
import sqlite3
import os
import sys
import json
import shutil
from datetime import datetime
from rapidfuzz import fuzz
import unicodedata
import re

def get_base_path():
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(__file__)

BASE_PATH = get_base_path()
BUNDLED_DB_PATH = os.path.join(BASE_PATH, "bhajans.db")
_configured_db_path = os.environ.get("BHAJANS_DB_PATH")
_seed_bundled_db = getattr(sys, 'frozen', False) and not _configured_db_path
if _configured_db_path:
    DB_PATH = _configured_db_path
elif _seed_bundled_db:
    _data_root = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    DB_PATH = os.path.join(_data_root, "SriSathyaSaiBhajans", "bhajans.db")
else:
    DB_PATH = BUNDLED_DB_PATH
STATIC_PATH = os.path.join(BASE_PATH, 'assets')

# Flask app should use the absolute static folder so bundled apps find assets
app = Flask(__name__, static_folder=STATIC_PATH)

# In-memory index objects
_vectorizer = None
_matrix = None
_ids = []
# title map for fuzzy matching: id -> original title
_titles = {}
_deities = {}
_index_lock = threading.Lock()


def normalize_text(s: str) -> str:
    if not s:
        return ''
    s = str(s)
    # Unicode normalize and remove diacritics
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    # remove punctuation except spaces
    s = re.sub(r"[^0-9a-z\s]", " ", s)
    # collapse spaces
    s = re.sub(r"\s+", " ", s).strip()
    return s

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    db_dir = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(db_dir, exist_ok=True)
    if _seed_bundled_db and not os.path.exists(DB_PATH) and os.path.exists(BUNDLED_DB_PATH):
        shutil.copy2(BUNDLED_DB_PATH, DB_PATH)
    conn = get_db_connection()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS songs (
            id INTEGER PRIMARY KEY,
            title TEXT,
            deity TEXT,
            tags TEXT,
            lyrics TEXT
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS saved_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_date TEXT NOT NULL,
            raw_lines TEXT NOT NULL,
            songs_json TEXT NOT NULL,
            include_thought INTEGER NOT NULL DEFAULT 0,
            thought_text TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()


def first_song_line(lyrics):
    for line in (lyrics or '').replace('\r\n', '\n').split('\n'):
        line = line.strip()
        if line and not re.match(r'^(lyrics|bhajan|song)\s*[:\-–—]?$', line, re.I):
            return line
    return ''


def validate_session_date(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.strptime(value, '%Y-%m-%d').date()
    except ValueError:
        return None
    return parsed.isoformat() if parsed.isoformat() == value else None


def session_to_dict(row, include_songs=True):
    result = {
        'id': row['id'],
        'session_date': row['session_date'],
        'date_label': datetime.strptime(row['session_date'], '%Y-%m-%d').strftime('%d-%m-%Y'),
        'raw_lines': row['raw_lines'],
        'include_thought': bool(row['include_thought']),
        'thought_text': row['thought_text']
    }
    if include_songs:
        result['songs'] = json.loads(row['songs_json'])
    else:
        result['song_count'] = len(json.loads(row['songs_json']))
    return result


def parse_session_songs(song_ids):
    if not isinstance(song_ids, list) or not song_ids:
        return None, 'at least one song is required'
    normalized_ids = []
    for song_id in song_ids:
        if isinstance(song_id, bool):
            return None, 'song IDs must be positive integers'
        try:
            parsed_id = int(song_id)
        except (TypeError, ValueError):
            return None, 'song IDs must be positive integers'
        if parsed_id <= 0 or str(parsed_id) != str(song_id):
            return None, 'song IDs must be positive integers'
        normalized_ids.append(parsed_id)

    conn = get_db_connection()
    songs = []
    for song_id in normalized_ids:
        row = conn.execute(
            'SELECT id, title, lyrics FROM songs WHERE id = ?', (song_id,)
        ).fetchone()
        if row is None:
            conn.close()
            return None, f'song ID {song_id} was not found'
        songs.append({
            'id': row['id'],
            'title': row['title'] or '',
            'first_line': first_song_line(row['lyrics'])
        })
    conn.close()
    return songs, None


def save_session_record(body, session_id=None):
    session_date = validate_session_date(body.get('session_date'))
    if not session_date:
        return None, ('session_date must be a valid YYYY-MM-DD date', 400)
    raw_lines = body.get('raw_lines', '')
    if not isinstance(raw_lines, str):
        return None, ('raw_lines must be a string', 400)

    songs, error = parse_session_songs(body.get('song_ids'))
    if error:
        return None, (error, 400)

    include_thought = body.get('include_thought', False)
    thought_text = body.get('thought_text', '')
    if not isinstance(include_thought, bool) or not isinstance(thought_text, str):
        return None, ('include_thought must be a boolean and thought_text must be a string', 400)

    conn = get_db_connection()
    values = (
        session_date,
        raw_lines,
        json.dumps(songs, ensure_ascii=False),
        int(include_thought),
        thought_text
    )
    if session_id is None:
        cursor = conn.execute(
            '''INSERT INTO saved_sessions
               (session_date, raw_lines, songs_json, include_thought, thought_text)
               VALUES (?, ?, ?, ?, ?)''',
            values
        )
        session_id = cursor.lastrowid
    else:
        cursor = conn.execute(
            '''UPDATE saved_sessions
               SET session_date = ?, raw_lines = ?, songs_json = ?,
                   include_thought = ?, thought_text = ?
               WHERE id = ?''',
            values + (session_id,)
        )
        if cursor.rowcount == 0:
            conn.close()
            return None, ('saved session not found', 404)
    conn.commit()
    row = conn.execute('SELECT * FROM saved_sessions WHERE id = ?', (session_id,)).fetchone()
    conn.close()
    return session_to_dict(row), None


@app.route('/sessions', methods=['GET'])
def list_sessions():
    conn = get_db_connection()
    rows = conn.execute(
        'SELECT * FROM saved_sessions ORDER BY session_date, id'
    ).fetchall()
    conn.close()
    return jsonify([session_to_dict(row, include_songs=False) for row in rows])


@app.route('/session', methods=['POST'])
def create_session():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({'error': 'JSON object required'}), 400
    result, error = save_session_record(body)
    if error:
        return jsonify({'error': error[0]}), error[1]
    return jsonify(result)


@app.route('/session/<int:session_id>', methods=['GET'])
def get_session(session_id):
    conn = get_db_connection()
    row = conn.execute(
        'SELECT * FROM saved_sessions WHERE id = ?', (session_id,)
    ).fetchone()
    conn.close()
    if row is None:
        return jsonify({'error': 'saved session not found'}), 404
    return jsonify(session_to_dict(row))


@app.route('/session/<int:session_id>', methods=['PUT'])
def update_session(session_id):
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({'error': 'JSON object required'}), 400
    result, error = save_session_record(body, session_id)
    if error:
        return jsonify({'error': error[0]}), error[1]
    return jsonify(result)


@app.route('/session/<int:session_id>', methods=['DELETE'])
def delete_session(session_id):
    conn = get_db_connection()
    cursor = conn.execute('DELETE FROM saved_sessions WHERE id = ?', (session_id,))
    conn.commit()
    conn.close()
    if cursor.rowcount == 0:
        return jsonify({'error': 'saved session not found'}), 404
    return jsonify({'status': 'deleted', 'id': session_id})


@app.route('/session/<int:session_id>/export', methods=['GET'])
def export_session(session_id):
    conn = get_db_connection()
    row = conn.execute(
        'SELECT * FROM saved_sessions WHERE id = ?', (session_id,)
    ).fetchone()
    conn.close()
    if row is None:
        return jsonify({'error': 'saved session not found'}), 404
    exported = session_to_dict(row)
    exported.update({'format': 'bhajan-session', 'version': 1})
    return jsonify(exported)


@app.route('/sessions/import', methods=['POST'])
def import_session():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({'error': 'JSON object required'}), 400
    session_date = validate_session_date(body.get('session_date'))
    if not session_date:
        return jsonify({'error': 'session_date must be a valid YYYY-MM-DD date'}), 400
    imported_songs = body.get('songs')
    if not isinstance(imported_songs, list) or not imported_songs:
        return jsonify({'error': 'export file must contain at least one song'}), 400
    songs = []
    for song in imported_songs:
        if not isinstance(song, dict):
            return jsonify({'error': 'each song must include an ID and first line'}), 400
        song_id = song.get('id')
        first_line = song.get('first_line')
        if (isinstance(song_id, bool) or not isinstance(song_id, int) or song_id <= 0
                or not isinstance(first_line, str)):
            return jsonify({'error': 'each song must include a positive integer ID and first_line'}), 400
        songs.append({
            'id': song_id,
            'title': song.get('title', '') if isinstance(song.get('title', ''), str) else '',
            'first_line': first_line
        })

    raw_lines = '\n'.join(f"ID: {song['id']}" for song in songs)
    # Keep exported song references during import, even when source IDs do not
    # exist in this database; the first lines let the recipient map them.
    include_thought = body.get('include_thought', False)
    thought_text = body.get('thought_text', '')
    if not isinstance(include_thought, bool) or not isinstance(thought_text, str):
        return jsonify({'error': 'include_thought must be a boolean and thought_text must be a string'}), 400
    conn = get_db_connection()
    cursor = conn.execute(
        '''INSERT INTO saved_sessions
           (session_date, raw_lines, songs_json, include_thought, thought_text)
           VALUES (?, ?, ?, ?, ?)''',
        (session_date, raw_lines, json.dumps(songs, ensure_ascii=False),
         int(include_thought), thought_text)
    )
    session_id = cursor.lastrowid
    conn.commit()
    row = conn.execute('SELECT * FROM saved_sessions WHERE id = ?', (session_id,)).fetchone()
    conn.close()
    return jsonify(session_to_dict(row))

def build_index():
    global _vectorizer, _matrix, _ids
    with _index_lock:
        from sklearn.feature_extraction.text import TfidfVectorizer

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, title, deity, tags, lyrics FROM songs")
        rows = cur.fetchall()
        conn.close()
        docs = []
        ids = []
        titles = {}
        deities = {}
        for r in rows:
            text = " ".join([r['title'] or '', r['deity'] or '', r['tags'] or '', r['lyrics'] or ''])
            docs.append(text)
            ids.append(r['id'])
            titles[r['id']] = r['title'] or ''
            deities[r['id']] = r['deity'] or ''
        if docs:
            _vectorizer = TfidfVectorizer(stop_words='english')
            _matrix = _vectorizer.fit_transform(docs)
            _ids = ids
            _titles.clear()
            _titles.update(titles)
            _deities.clear()
            _deities.update(deities)
        else:
            _vectorizer = None
            _matrix = None
            _ids = []
            _titles.clear()
            _deities.clear()

@app.route('/')
def index():
    return send_from_directory(BASE_PATH, 'sai-bhajans.html')

@app.route('/guide')
def user_guide():
    return send_from_directory(BASE_PATH, 'user-guide.html')

@app.route('/search')
def search():
    q = request.args.get('q', '').strip()
    qn = normalize_text(q)
    limit = int(request.args.get('limit', '10'))
    mode = request.args.get('mode', 'combined').lower()  # tfidf | fuzzy | combined
    if not q:
        return jsonify({'error': 'query param `q` required'}), 400
    # ensure index/titles are available for requested mode
    if mode in ('tfidf', 'combined'):
        if _vectorizer is None or _matrix is None:
            build_index()
        if _vectorizer is None or _matrix is None:
            return jsonify({'results': []})
        from sklearn.metrics.pairwise import cosine_similarity
        import numpy as np

        qv = _vectorizer.transform([q])
        sims = cosine_similarity(qv, _matrix)[0]
        # initial ordering by TF-IDF similarity
        idx_order = np.argsort(-sims)
        # ensure any exact normalized-title matches appear first
        # consider normalized equality or prefix/containment as an exact-like match
        exact_idxs = [i for i, sid in enumerate(_ids) if (lambda t: t == qn or qn.startswith(t) or t.startswith(qn))(normalize_text(_titles.get(sid, '')))]
        # move exact indices to front preserving their order
        idx_list = [int(i) for i in idx_order]
        for ei in reversed(exact_idxs):
            if ei in idx_list:
                idx_list.remove(ei)
            idx_list.insert(0, ei)
        idx_order = idx_list[:limit]
    else:
        # fuzzy-only: ensure titles present
        if not _titles:
            build_index()
        # compute fuzzy score across all titles and deities (use cached deities)
        scores = []
        qn = normalize_text(q)
        for i, sid in enumerate(_ids):
            title = _titles.get(sid, '')
            deity = _deities.get(sid, '')
            tnorm = normalize_text(title)
            score_title = fuzz.token_sort_ratio(qn, tnorm) if title else 0
            score_deity = fuzz.token_sort_ratio(qn, normalize_text(deity)) if deity else 0
            score = max(score_title, score_deity, 0)
            # explicit exact-match boost (highest possible fuzzy score)
            if tnorm == qn or qn.startswith(tnorm) or tnorm.startswith(qn):
                score = 100
            scores.append((i, score))
        # sort by fuzzy score desc
        scores.sort(key=lambda x: -x[1])
        idx_order = [s[0] for s in scores[:limit]]
    results = []
    conn = get_db_connection()
    cur = conn.cursor()
    # process selected indexes depending on mode
    for idx in idx_order:
        sid = _ids[idx]
        if mode == 'tfidf':
            score = float(sims[idx])
        elif mode == 'combined':
            tfidf_score = float(sims[idx])
            title = _titles.get(sid, '')
            fuzzy_title = fuzz.token_sort_ratio(qn, normalize_text(title)) / 100.0
            cur.execute("SELECT deity, tags FROM songs WHERE id=?", (sid,))
            _row = cur.fetchone()
            deity = _row['deity'] if _row else ''
            fuzzy_deity = fuzz.token_sort_ratio(qn, normalize_text(deity)) / 100.0
            qlen = len(q)
            fuzzy_weight = 0.35 if qlen <= 30 else 0.15
            score = (0.85 * tfidf_score) + (fuzzy_weight * max(fuzzy_title, fuzzy_deity))
            # boost exact normalized title matches to ensure top placement
            if normalize_text(title) == qn or qn.startswith(normalize_text(title)) or normalize_text(title).startswith(qn):
                score = max(score, 0.99)
        else:  # fuzzy-only
            # score was computed earlier as integer 0-100 in scores list; convert to 0-1
            # to fetch that, compute again for this sid
            title = _titles.get(sid, '')
            fuzzy_score = max(fuzz.token_sort_ratio(normalize_text(q), normalize_text(title)), 0) / 100.0
            cur.execute("SELECT deity, tags FROM songs WHERE id=?", (sid,))
            _row = cur.fetchone()
            deity = _row['deity'] if _row else ''
            fuzzy_deity = max(fuzz.token_sort_ratio(normalize_text(q), normalize_text(deity)), 0) / 100.0
            score = max(fuzzy_score, fuzzy_deity)
        cur.execute("SELECT id, title, deity, tags FROM songs WHERE id=?", (sid,))
        r = cur.fetchone()
        if r:
            results.append({'id': r['id'], 'title': r['title'], 'deity': r['deity'], 'tags': r['tags'], 'score': score})
    conn.close()
    return jsonify({'results': results})

@app.route('/reindex', methods=['POST'])
def reindex():
    # rebuild index in background thread
    thread = threading.Thread(target=build_index, daemon=True)
    thread.start()
    return jsonify({'status': 'reindex started'})


@app.route('/song/<int:song_id>')
def get_song(song_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id, title, deity, tags, lyrics FROM songs WHERE id=?', (song_id,))
    r = cur.fetchone()
    conn.close()
    if not r:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'id': r['id'], 'title': r['title'], 'deity': r['deity'], 'tags': r['tags'], 'lyrics': r['lyrics']})


@app.route('/song', methods=['POST'])
def create_song():
    body = request.get_json() or {}
    title = body.get('title', '').strip()
    deity = body.get('deity', '').strip()
    tags = body.get('tags', '').strip()
    lyrics = body.get('lyrics', '').strip()
    if not title or not lyrics:
        return jsonify({'error': 'title and lyrics required'}), 400
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('INSERT INTO songs (title, deity, tags, lyrics) VALUES (?, ?, ?, ?)', (title, deity, tags, lyrics))
    conn.commit()
    song_id = cur.lastrowid
    conn.close()
    # rebuild index in background
    threading.Thread(target=build_index, daemon=True).start()
    return jsonify({'id': song_id, 'status': 'created'})


@app.route('/song/<int:song_id>', methods=['DELETE'])
def delete_song(song_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id FROM songs WHERE id=?', (song_id,))
    r = cur.fetchone()
    if not r:
        conn.close()
        return jsonify({'error': 'not found'}), 404
    cur.execute('DELETE FROM songs WHERE id=?', (song_id,))
    conn.commit()
    conn.close()
    # rebuild index in background
    threading.Thread(target=build_index, daemon=True).start()
    return jsonify({'status': 'deleted', 'id': song_id})


@app.route('/autocomplete')
def autocomplete():
    q = request.args.get('q', '').strip()
    limit = int(request.args.get('limit', '10'))
    if not q:
        return jsonify({'suggestions': []})
    # ensure titles available
    if not _titles:
        build_index()
    # compute fuzzy score against titles and deity, but prioritize exact normalized matches
    qn = normalize_text(q)
    scores = []
    conn = get_db_connection()
    cur = conn.cursor()
    for sid in _ids:
        title = _titles.get(sid, '')
        tnorm = normalize_text(title)
        score_title = fuzz.token_sort_ratio(qn, tnorm)
        # get deity for small boost
        cur.execute('SELECT deity FROM songs WHERE id=?', (sid,))
        row = cur.fetchone()
        deity = row['deity'] if row else ''
        dnorm = normalize_text(deity)
        score_deity = fuzz.token_sort_ratio(qn, dnorm) if deity else 0
        score = max(score_title, score_deity)
        if tnorm == qn:
            score = 100
        if score > 20:
            scores.append((sid, score, title, deity))
    conn.close()
    scores.sort(key=lambda x: -x[1])
    seen = set()
    suggestions = []
    for sid, score, title, deity in scores:
        key = (title.lower(), deity.lower() if deity else '')
        if key in seen:
            continue
        seen.add(key)
        suggestions.append({'id': sid, 'title': title, 'deity': deity, 'score': score/100.0})
        if len(suggestions) >= limit:
            break
    return jsonify({'suggestions': suggestions})


@app.route('/images_manifest')
def images_manifest():
    # Walk the assets/images directory on the server and return per-deity image URLs
    images_root = os.path.join(os.path.dirname(__file__), 'assets', 'images')
    result = {}
    if not os.path.isdir(images_root):
        return jsonify(result)
    for entry in sorted(os.listdir(images_root)):
        p = os.path.join(images_root, entry)
        if os.path.isdir(p):
            files = []
            for fname in sorted(os.listdir(p)):
                ext = fname.split('.')[-1].lower()
                if ext in ('jpg','jpeg','png','gif','webp','bmp','svg'):
                    # construct URL relative to server root
                    files.append(f"/assets/images/{entry}/{fname}")
            if files:
                result[entry] = files
    return jsonify(result)

if __name__ == '__main__':
    print("Starting Sri Sathya Sai Bhajans server on http://127.0.0.1:8000", flush=True)
    init_db()
    # Build the search index in the background so packaged macOS builds start listening promptly.
    if os.path.exists(DB_PATH):
        threading.Thread(target=build_index, daemon=True).start()
    app.run(host='0.0.0.0', port=8000)
