"""Local lexical passage retrieval for a small, multilingual FAQ."""
import re
from collections import Counter
from math import log
from textwrap import wrap

from .models import Article

STOP = set('как что это где когда для или если мне меня мой моя мои наш нас вам вас его есть хочу нужно можно надо почему чтобы подскажите пожалуйста здравствуйте привет сделать какой какая какие сколько при про через могу получить очень еще уже the and how can you please with'.split())


def terms(text):
    words = re.findall(r'[^\W_]+', text.casefold().replace('ё', 'е'))
    return {w[:5] if len(w) > 5 and re.fullmatch('[а-я]+', w) else w
            for w in words if w not in STOP and (len(w) >= 3 or w.isdigit() or w in ('ai', 'ии', 'ip', 'id'))}


def retrieve(question, limit=3):
    query = terms(question[:1500])
    if not query:
        return []
    hits, frequency = [], Counter()
    count = 0
    rows = Article.objects.filter(published=True).order_by('-updated_at').values_list('title', 'body')
    for title, body in rows.iterator(chunk_size=100):
        heading = query & terms(title)
        for paragraph in re.split(r'\n\s*\n', body):
            for part in wrap(paragraph, width=1050, replace_whitespace=False, break_on_hyphens=False):
                count += 1
                matched = query & terms(part) | heading
                if matched:
                    frequency.update(matched)
                    hits.append((matched, heading, title, part))
    weights = {word: 1 + log((count + 1) / (freq + 1)) for word, freq in frequency.items()}

    def rank(hit):
        matched, heading, *_ = hit
        return sum(weights[w] * (1.6 if w in heading else 1) for w in matched)

    ranked = sorted(hits, key=rank, reverse=True)
    return [{'title': title, 'text': part} for matched, _, title, part in ranked
            if len(matched) >= min(2, max(1, len(query) // 2))][:limit]
