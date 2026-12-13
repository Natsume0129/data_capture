import json
import re
from datetime import datetime
from pathlib import Path
from .content import ORDER
from .prompts import PROMPTS, PROMPT_COUNT

def valid_name(name):
    return bool(name and len(name) <= 80 and name == name.strip() and
                not re.search(r'[<>:"/\\|?*\x00-\x1f]', name) and not name.endswith('.') and
                name.split('.')[0].upper() not in {'CON', 'PRN', 'AUX', 'NUL',
                    *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))})

class Session:
    def __init__(self, root, name, n, language, camera):
        if not valid_name(name) or not 1 <= n <= PROMPT_COUNT or language not in PROMPTS:
            raise ValueError('Invalid participant name or repetition count')
        self.path = Path(root) / name
        self.path.mkdir(parents=True, exist_ok=False)
        for category in ORDER:
            (self.path / category).mkdir()
        (self.path / '_incomplete').mkdir()
        self.trials = [(category, rep) for category in ORDER for rep in range(1, n + 1)]
        self.prompts = [dict(prompt_id=i + 1, prompt_text=PROMPTS[language][i],
                             prompt_zh=PROMPTS['zh'][i], prompt_ja=PROMPTS['ja'][i])
                        for i in range(n)]
        self.data = dict(tester_name=name, n=n, language=language, order=list(ORDER),
                         prompt_order='sequential', prompts=self.prompts,
                         started_at=datetime.now().astimezone().isoformat(), camera=camera,
                         status='running', clips=[])
        self.save()

    def save(self):
        temp = self.path / 'session.json.tmp'
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(self.path / 'session.json')

    def pending_path(self, index):
        category, rep = self.trials[index]
        return self.path / '_incomplete' / f'{category}_{rep:03d}.mp4'

    def accept(self, index, report):
        category, rep = self.trials[index]
        destination = self.path / category / f'{category}_{rep:03d}.mp4'
        self.pending_path(index).rename(destination)
        self.data['clips'].append(dict(category=category, repetition=rep,
                                       file=str(destination.relative_to(self.path)), **report,
                                       **self.prompts[index]))
        self.save()

    def finish(self, status):
        self.data['status'] = status
        self.data['ended_at'] = datetime.now().astimezone().isoformat()
        self.save()
