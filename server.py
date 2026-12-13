from flask import Flask, request, jsonify, send_from_directory
import threading
import sqlite3
import os
import shutil
import sys
import json
from datetime import datetime
from rapidfuzz import fuzz
import unicodedata
import re

def get_base_path():
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(__file__)

BASE_PATH = get_base_path()
STATIC_PATH = os.path.join(BASE_PATH, 'assets')

def get_database_path():
    override_path = os.environ.get('BHAJANS_DB_PATH')
    if override_path:
        return override_path
    if not getattr(sys, 'frozen', False):
        shared_db_path = os.path.join('D:\\', 'Samithi', 'bhajans.db')
        if sys.platform == 'win32' and os.path.isfile(shared_db_path):
            return shared_db_path
        return os.path.join(BASE_PATH, "bhajans.db")

    if sys.platform == 'win32':
        data_root = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    elif sys.platform == 'darwin':
        data_root = os.path.expanduser('~/Library/Application Support')
    else:
        data_root = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')

    data_dir = os.path.join(data_root, 'SriSathyaSaiBhajansSlidesServer')
    os.makedirs(data_dir, exist_ok=True)
    database_path = os.path.join(data_dir, 'bhajans.db')
    if not os.path.exists(database_path):
        shutil.copy2(os.path.join(BASE_PATH, 'bhajans.db'), database_path)
    return database_path

DB_PATH = get_database_path()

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
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY,
            date_label TEXT,
            created_at TEXT,
            song_ids TEXT,
            raw_lines TEXT,
            include_thought INTEGER NOT NULL DEFAULT 0,
            thought_text TEXT NOT NULL DEFAULT ''
        )
    ''')
    columns = {row['name'] for row in cur.execute('PRAGMA table_info(sessions)').fetchall()}
    if 'include_thought' not in columns:
        cur.execute("ALTER TABLE sessions ADD COLUMN include_thought INTEGER NOT NULL DEFAULT 0")
    if 'thought_text' not in columns:
        cur.execute("ALTER TABLE sessions ADD COLUMN thought_text TEXT NOT NULL DEFAULT ''")
    conn.commit()
    conn.close()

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


@app.route('/sessions')
def list_sessions():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id, date_label, created_at, song_ids, include_thought, thought_text FROM sessions ORDER BY created_at DESC')
    rows = cur.fetchall()
    conn.close()
    sessions = []
    for r in rows:
        song_ids = json.loads(r['song_ids'] or '[]')
        sessions.append({
            'id': r['id'],
            'date_label': r['date_label'],
            'created_at': r['created_at'],
            'song_count': len(song_ids),
            'has_thought': bool(r['include_thought'] and (r['thought_text'] or '').strip())
        })
    return jsonify({'sessions': sessions})

@app.route('/session', methods=['POST'])
def create_session():
    body = request.get_json() or {}
    song_ids = body.get('song_ids')
    raw_lines = body.get('raw_lines', '').strip()
    include_thought = body.get('include_thought', False)
    thought_text = body.get('thought_text', '')
    if not song_ids or not isinstance(song_ids, list) or len(song_ids) == 0:
        return jsonify({'error': 'song_ids list required'}), 400
    if not isinstance(include_thought, bool) or not isinstance(thought_text, str):
        return jsonify({'error': 'invalid thought settings'}), 400
    song_ids = [int(i) for i in song_ids]
    date_label = datetime.now().strftime('%d-%m-%Y')
    created_at = datetime.utcnow().isoformat() + 'Z'
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('INSERT INTO sessions (date_label, created_at, song_ids, raw_lines, include_thought, thought_text) VALUES (?, ?, ?, ?, ?, ?)',
                (date_label, created_at, json.dumps(song_ids), raw_lines, int(include_thought), thought_text))
    conn.commit()
    session_id = cur.lastrowid
    conn.close()
    return jsonify({'id': session_id, 'date_label': date_label, 'status': 'created'})

@app.route('/session/<int:session_id>')
def get_session(session_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id, date_label, created_at, song_ids, raw_lines, include_thought, thought_text FROM sessions WHERE id = ?', (session_id,))
    r = cur.fetchone()
    conn.close()
    if not r:
        return jsonify({'error': 'not found'}), 404
    song_ids = json.loads(r['song_ids'] or '[]')
    return jsonify({
        'id': r['id'],
        'date_label': r['date_label'],
        'created_at': r['created_at'],
        'song_ids': song_ids,
        'raw_lines': r['raw_lines'] or '',
        'include_thought': bool(r['include_thought']),
        'thought_text': r['thought_text'] or ''
    })

@app.route('/session/<int:session_id>', methods=['DELETE'])
def delete_session(session_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id FROM sessions WHERE id = ?', (session_id,))
    if not cur.fetchone():
        conn.close()
        return jsonify({'error': 'not found'}), 404
    cur.execute('DELETE FROM sessions WHERE id = ?', (session_id,))
    conn.commit()
    conn.close()
    return jsonify({'status': 'deleted', 'id': session_id})

@app.route('/session/<int:session_id>', methods=['PUT'])
def update_session(session_id):
    body = request.get_json() or {}
    song_ids = body.get('song_ids')
    raw_lines = body.get('raw_lines', '').strip()
    include_thought = body.get('include_thought', False)
    thought_text = body.get('thought_text', '')
    if not song_ids or not isinstance(song_ids, list) or len(song_ids) == 0:
        return jsonify({'error': 'song_ids list required'}), 400
    if not isinstance(include_thought, bool) or not isinstance(thought_text, str):
        return jsonify({'error': 'invalid thought settings'}), 400
    song_ids = [int(i) for i in song_ids]
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id FROM sessions WHERE id = ?', (session_id,))
    if not cur.fetchone():
        conn.close()
        return jsonify({'error': 'not found'}), 404
    cur.execute('UPDATE sessions SET song_ids = ?, raw_lines = ?, include_thought = ?, thought_text = ? WHERE id = ?',
                (json.dumps(song_ids), raw_lines, int(include_thought), thought_text, session_id))
    conn.commit()
    # Get updated session data
    cur.execute('SELECT id, date_label, created_at, song_ids, raw_lines, include_thought, thought_text FROM sessions WHERE id = ?', (session_id,))
    r = cur.fetchone()
    conn.close()
    return jsonify({
        'id': r['id'],
        'date_label': r['date_label'],
        'created_at': r['created_at'],
        'status': 'updated'
    })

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
    init_db()
    print("Starting Sri Sathya Sai Bhajans server on http://127.0.0.1:8000", flush=True)
    # Build the search index in the background so packaged macOS builds start listening promptly.
    if os.path.exists(DB_PATH):
        threading.Thread(target=build_index, daemon=True).start()
    app.run(host='0.0.0.0', port=8000)
