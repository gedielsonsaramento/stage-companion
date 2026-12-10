from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote, quote
import json, time, os, secrets, hmac, threading, base64, hashlib, re, subprocess, ipaddress, shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG_PATH_NEW = BASE / "server_config_0_6B.json"
CFG_PATH_OLD = BASE / "server_config_0_5A.json"
CFG_PATH = CFG_PATH_NEW if CFG_PATH_NEW.exists() else CFG_PATH_OLD
if not CFG_PATH.exists():
    raise FileNotFoundError("Nao encontrei server_config_0_6B.json nem server_config_0_5A.json na mesma pasta.")
CFG = json.loads(CFG_PATH.read_text(encoding="utf-8"))
HOST = CFG.get("bind", "0.0.0.0")
PORT = int(CFG.get("port", 8080))
PWA_CODE = str(CFG["pwa_access_code"])
PC_TOKEN = str(CFG["pc_token"])
SESSION_TTL = int(CFG.get("session_hours", 8)) * 3600
REMEMBER_DAYS = max(1, min(int(CFG.get("remember_days", 365)), 3650))
PERSIST_TTL = max(SESSION_TTL, REMEMBER_DAYS * 86400)
AUTH_KEY = hashlib.sha256(("StageCompanion-PWA|" + PC_TOKEN + "|" + PWA_CODE).encode("utf-8")).digest()
REDELIVER = int(CFG.get("redelivery_seconds", 30))
MAX_QUEUE = int(CFG.get("max_queue", 200))
CHURCH_NAME = str(CFG.get("church_name", "AD Madureira"))[:80]
ALERT_PRESETS = CFG.get("alert_presets", []) if isinstance(CFG.get("alert_presets", []), list) else []
MESSAGE_PRESETS = CFG.get("message_presets", ["Hino da Harpa Cristã — nº {1} e nº {2}", "Comparecer à recepção", "Verificar equipe de som", "Atenção ao tempo", "Aviso importante"])
if not isinstance(MESSAGE_PRESETS, list):
    MESSAGE_PRESETS = []
QFILE = BASE / "stage_queue_0_5A.json"  # preserva a fila validada da 0.5A
PUBLIC_CFG_FILE = BASE / "stage_public_config_0_6B.json"
DRAFTS_FILE = BASE / "stage_shared_drafts_0_6B.json"
PRESETS_FILE = BASE / "stage_shared_presets_0_6B.json"
BACKGROUND_FILE = BASE / "stage_pwa_background_0_6B.bin"
BACKGROUND_META_FILE = BASE / "stage_pwa_background_0_6B.json"
REPLICA_STATE_FILE = BASE / "stage_replica_state_rp1.json"
TEAM_CHAT_FILE = BASE / "stage_team_chat_hf3t.json"  # novo estado isolado, HF3S-HF2 intacta
TEAM_CHAT = {"revision": 0, "messages": [], "playbacks": {}}
# HF5 RC1: anexos em area temporaria, isolados da fila e da Setlist.
# Valores conservadores para Samsung J320M/Android 5.1.1.
# Fora de Downloads: diretorio privado do Termux, sem acesso de outros apps.
TEAM_FILES_HOME = Path(os.environ.get("STAGE_TEAM_STORAGE_HOME") or os.environ.get("HOME") or str(BASE))
TEAM_FILES_PATH = TEAM_FILES_HOME / "stage_team_files_hf5.json"
TEAM_FILES_DIR = TEAM_FILES_HOME / "stage_team_file_blobs_hf5"
TEAM_FILE_PART_DIR = TEAM_FILES_HOME / "stage_team_file_parts_hf5"
TEAM_FILES = {"entries": {}}
TEAM_FILE_MAX = 8 * 1024 * 1024        # compatibilidade inicial no Termux antigo
TEAM_FILE_QUOTA = 96 * 1024 * 1024
TEAM_FILE_FREE_RESERVE = 64 * 1024 * 1024

def team_file_capacity():
    """Limites adaptativos; no Termux legado conserva as salvaguardas da HF5-RC1.

    Em servidor Linux moderno as cotas acompanham o espaço disponível,
    deixando reserva para o SO e espaço extra para montar os chunks.
    Sem limites de tamanho fixos por produto; sempre limitado pelo disco.
    """
    mode = os.environ.get("STAGE_TEAM_FILES_MODE", "").strip().lower()
    disk = shutil.disk_usage(str(TEAM_FILES_HOME))
    android = bool(os.environ.get("ANDROID_ROOT")) or str(TEAM_FILES_HOME).startswith('/data/data/com.termux/')
    ram_total = 0
    if android:
        try:
            for row in Path('/proc/meminfo').read_text(encoding='utf-8').splitlines():
                if row.startswith('MemTotal:'):
                    ram_total = int(row.split()[1]) * 1024
                    break
        except (OSError, ValueError, IndexError):
            pass
    # Samsung Android 5.1 continua protegido. Um Android moderno com RAM e
    # armazenamento maiores migra sozinho para o modo adaptativo.
    legacy = mode == "legacy" or (mode != "adaptive" and android and
            (ram_total < 3 * 1024 ** 3 or disk.total < 64 * 1024 ** 3))
    if legacy:
        return {"max": TEAM_FILE_MAX, "quota": TEAM_FILE_QUOTA,
                "reserve": TEAM_FILE_FREE_RESERVE, "adaptive": False}
    reserve = max(512 * 1024 * 1024, disk.total // 20)
    usable = max(0, disk.free - reserve)
    # A reserva deriva do espaço livre; não precisa varrer milhares de partes
    # a cada chunk de um arquivo grande.
    used = 0
    # Nunca reservar mais que metade da área livre para anexos;
    # a montagem completa requer temporariamente espaço extra.
    budget = usable // 2
    quota = used + budget
    per_file = min(budget // 2, usable // 3)
    return {"max": max(0, per_file), "quota": quota,
            "reserve": reserve, "adaptive": True}

TEAM_FILE_TTL = 48 * 3600             # 48h temporario no Samsung
TEAM_FILE_CHUNK = 65536
TEAM_FILE_UPLOAD_CHUNK_MAX = 512 * 1024
TEAM_FILE_PART_TTL = 3600
TEAM_FILE_LOCK = threading.RLock()  # jamais bloquear o LOCK de visitantes/Harpa durante upload
FILE_RATE = {}

# PLAYBACK-HF12-RC1: state isolated from visitors, worship, Harpa and chat.
# Only authenticated PC operator commands control transport; a separate one-time
# code pairs one browser without revoking existing receivers. Ordinary PWAs do not control.
PLAY_LOCK = threading.RLock()
PLAY_WAIT = threading.Condition(PLAY_LOCK)
PLAY_WAITERS = set()
PLAY = {
    "pair_code": "", "pair_expires": 0,
    "seq": 0, "command": None, "ack_seq": 0, "ack_result": None, "status": "desconectado", "detail": "",
    "media": None, "updated_at": 0
}
PLAY_ATTEMPTS = {}
PLAY_RECEIVERS = {}  # sha256(token) -> receiver; never return token digests
PLAY_MAX_RECEIVERS = 2  # cap Android legacy long-poll concurrency
PLAY_TTL = 30
PLAY_COMMAND_TTL = 8
# HF13: multiple REMOTE CONTROLLERS. Never an additional receiver or audio output.
REMOTE_LOCK = threading.RLock()
REMOTE_CONTROLLERS = {}   # sha256 token -> {name, created, seen}
REMOTE_PAIR = {'code': '', 'expires': 0}
REMOTE_LEGACY_FILE = TEAM_FILES_HOME / 'stage_playback_remote_hf13.json'
REMOTE_FILE = TEAM_FILES_HOME / 'stage_playback_remote_hf18.json'

def remote_save():
    tmp = REMOTE_FILE.with_suffix('.new')
    try:
        tmp.write_text(json.dumps(REMOTE_CONTROLLERS, ensure_ascii=False), encoding='utf-8')
        os.chmod(str(tmp), 0o600)
        os.replace(str(tmp), str(REMOTE_FILE))
    except OSError:
        try: tmp.unlink()
        except OSError: pass

def remote_load():
    try:
        data = json.loads((REMOTE_FILE if REMOTE_FILE.is_file() else REMOTE_LEGACY_FILE).read_text(encoding='utf-8'))
        if not isinstance(data, dict): return
        with REMOTE_LOCK:
            for key, item in data.items():
                if re.fullmatch('[a-f0-9]{64}', key) and isinstance(item, dict):
                    REMOTE_CONTROLLERS[key] = {'name': str(item.get('name') or 'Controle')[:48],
                                               'created': int(item.get('created') or 0), 'seen': 0, 'managed':item.get('managed')}
    except (OSError, ValueError, TypeError): pass

def remote_authorized(headers):
    token = str(headers.get('X-Remote-Token') or '')
    if len(token) < 30 or len(token) > 90: return False
    key = hashlib.sha256(token.encode('utf-8')).hexdigest()
    with REMOTE_LOCK:
        record = REMOTE_CONTROLLERS.get(key)
        if record and record.get('managed') and not role_credential_current(key,record['managed'],('remote',)): return False
        if record: record['seen'] = time.time()
        return bool(record)

PLAYBACK_LEGACY_FILE = TEAM_FILES_HOME / 'stage_playback_hf12.json'
PLAYBACK_FILE = TEAM_FILES_HOME / 'stage_playback_hf18.json'

def play_save():
    tmp = PLAYBACK_FILE.with_suffix('.new')
    data = {'receivers': {k:{'id':v['id'],'name':v['name'],'managed':v.get('managed')} for k,v in PLAY_RECEIVERS.items()},
            'seq':PLAY['seq'],'media':PLAY['media']}
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        os.chmod(str(tmp), 0o600)
        os.replace(str(tmp), str(PLAYBACK_FILE))
    except OSError:
        try: tmp.unlink()
        except OSError: pass

def play_load():
    try:
        migrating = not PLAYBACK_FILE.is_file()
        data = json.loads((PLAYBACK_LEGACY_FILE if migrating else PLAYBACK_FILE).read_text(encoding='utf-8'))
        if not isinstance(data, dict): return
        with PLAY_LOCK:
            PLAY['seq'] = max(0,int(data.get('seq') or 0))
            PLAY['media'] = data.get('media') if isinstance(data.get('media'),dict) else None
            if migrating:
                old_token = str(data.get('receiver_token') or '')
                if 30 <= len(old_token) <= 90:
                    digest = hashlib.sha256(old_token.encode('utf-8')).hexdigest()
                    PLAY_RECEIVERS[digest] = {'id':digest[:16], 'name':'Playback',
                        'seen':0,'skip_seq':PLAY['seq'],'received_seq':0,'ack':None,'managed':None}
                    PLAY['media'] = data.get('media') if isinstance(data.get('media'),dict) else None
                # Copy auth only on first successful promotion; never modify legacy auth.
                play_save()
            for key, v in list(data.get('receivers', {}).items())[:PLAY_MAX_RECEIVERS]:
                if re.fullmatch('[a-f0-9]{64}', key) and re.fullmatch('[a-f0-9]{16}',v['id']):
                    PLAY_RECEIVERS[key] = {'id':v['id'],'name':str(v['name'])[:48],
                        'seen':0,'skip_seq':PLAY['seq'],'received_seq':0,'ack':None,'managed':v.get('managed')}
    except (OSError, ValueError, TypeError, AttributeError, KeyError): pass

# PC2: enrollment is opt-in and separate from chat ownership and login.
ROLE_GUARD = threading.RLock()
ROLE_ROWS = {}
ROLE_FILE = TEAM_FILES_HOME / 'stage_playback_role_devices_hf18.json'
ROLE_OP_SESSION = os.environ.get('STAGE_PLAYBACK_OPERATOR_SESSION', '')
ROLE_CARDS_ENABLED = len(ROLE_OP_SESSION) >= 32 and ROLE_OP_SESSION != PC_TOKEN
ROLE_NAMES = {'portaria','remote','principal','reserva','revogado'}

def role_load():
    try:
        rows=json.loads(ROLE_FILE.read_text(encoding='utf-8'))
        for ident,row in list(rows.items())[:64]:
            if re.fullmatch(r'[0-9a-f]{64}',ident) and row.get('role') in ROLE_NAMES:
                ROLE_ROWS[ident]={'id':ident[:24],'name':str(row.get('name') or 'PWA')[:48],
                    'role':row['role'],'rev':str(row['rev']),'seen':0,'legacy':[]}
    except (OSError, ValueError, TypeError, AttributeError, KeyError): pass

def role_save():
    tmp=ROLE_FILE.with_suffix('.new')
    data={key:{k:v for k,v in row.items() if k in ('name','role','rev')}
          for key,row in ROLE_ROWS.items() if row['role'] in ROLE_NAMES}
    tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    os.chmod(str(tmp),0o600)
    os.replace(str(tmp),str(ROLE_FILE))

def role_token(key,row):
    return hmac.new(PC_TOKEN.encode(),('pc2-device:'+key+':'+row['rev']+':'+row['role']).encode(),hashlib.sha256).hexdigest()

def role_credential_current(token_hash,key,kinds):
    row=ROLE_ROWS.get(key)
    return bool(ROLE_CARDS_ENABLED and row and row['role'] in kinds and hmac.compare_digest(token_hash,role_hash(role_token(key,row))))

def role_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

def role_prune(now):
    for k,row in list(ROLE_ROWS.items()):
        if row['role']=='pendente' and now-row['seen']>600:
            del ROLE_ROWS[k]

def role_browser(data):
    if not isinstance(data,dict): return {'ok':False,'error':'dados_invalidos'},400
    secret=data.get('browser_key')
    if not isinstance(secret,str) or not re.fullmatch(r'[a-f0-9]{64}',secret):
        return {'ok':False,'error':'identificacao_invalida'},400
    key=role_hash(secret)
    with ROLE_GUARD:
        now=time.time();role_prune(now)
        row=ROLE_ROWS.get(key)
        ask=data.get('action')=='request'
        if ask and not clean(data.get('name'),48): return {'ok':False,'error':'informe_nome'},400
        if not row and not ask: return {'ok':False,'error':'sem_vinculo'},404
        if not row:
            if len(ROLE_ROWS)>=64:return {'ok':False,'error':'limite_aparelhos'},409
            row={'id':key[:24],'name':'','role':'pendente','rev':secrets.token_hex(12),'seen':now,'legacy':[]}
            ROLE_ROWS[key]=row
        if ask:
            name=clean(data.get('name'),48)
            if not name: return {'ok':False,'error':'informe_nome'},400
            old_name=row['name']
            row['name']=name
            if row['role'] in ('portaria','principal','reserva','remote') and old_name!=name:
                try: role_save()
                except OSError:
                    row['name']=old_name
                    return {'ok':False,'error':'nome_nao_salvo'},500
                with PLAY_LOCK,REMOTE_LOCK:
                    hashed=role_hash(role_token(key,row))
                    for records,save in ((PLAY_RECEIVERS,play_save),(REMOTE_CONTROLLERS,remote_save)):
                        if hashed in records:
                            records[hashed]['name']=name
                            save()
            if row['role']=='revogado':
                row.update(role='pendente',rev=secrets.token_hex(12))
                role_save()
            if row['role']=='pendente':
                row['legacy']=[role_hash(t) for t in (data.get('old_receiver'),data.get('old_remote'))
                               if isinstance(t,str) and 30<=len(t)<=90]
        row['seen']=now
        role=row['role']
        token=role_token(key,row) if role in ('principal','reserva','remote') else ''
        # Do not reissue a credential after manual unpair: request fresh approval.
        if token:
            with PLAY_LOCK,REMOTE_LOCK:
                if role_hash(token) not in (REMOTE_CONTROLLERS if role=='remote' else PLAY_RECEIVERS):
                    row.update(role='revogado',rev=secrets.token_hex(12),legacy=[])
                    role_save();role='revogado';token=''
        return {'ok':True,'id':row['id'],'role':role,'name':row['name'],'revision':row['rev'],'token':token},200

def role_operator(data):
    proof=data.get('operator_session')
    if not ROLE_CARDS_ENABLED or not isinstance(proof,str) or not hmac.compare_digest(proof,ROLE_OP_SESSION):
        return {'ok':False,'error':'operator_session_required'},403
    with ROLE_GUARD:
        now=time.time();role_prune(now)
        if data['action']=='pc2_roles_list':
            cards=[]
            with PLAY_LOCK:
                snap=play_snapshot()
                active={r['id']:r for r in snap['receivers']}
                latest=PLAY['command'] or {}
                for key,r in ROLE_ROWS.items():
                    if r['role']=='revogado': continue
                    card={'id':r['id'],'name':r['name'],'role':r['role'],'online':now-r['seen']<24,'revision':r['rev']}
                    if r['role'] in ('principal','reserva'):
                        peer=PLAY_RECEIVERS.get(role_hash(role_token(key,r)))
                        x=active.get(peer['id'],{}) if peer else {}
                        card['online']=bool(x.get('online'))
                        if latest.get('command') and x.get('requested'):
                            card['command']={'seq':snap['seq'],'action':latest['command'],'phase':x['phase']}
                            if x.get('ack'):
                                card['command']['status']=x['ack']['status']
                        elif not card['online']:
                            card['command']={'phase':'offline'}
                    cards.append(card)
            return {'ok':True,'devices':sorted(cards,key=lambda r:(r['role']!='pendente',not r['online'],r['name'].casefold()))},200
        role=data.get('role')
        if not isinstance(role,str) or role not in ROLE_NAMES:
            return {'ok':False,'error':'funcao_invalida'},400
        selected=next(((k,r) for k,r in ROLE_ROWS.items() if r['id']==data.get('id')),None)
        if not selected:return {'ok':False,'error':'aparelho_nao_encontrado'},404
        key,row=selected
        if data.get('revision')!=row['rev']: return {'ok':False,'error':'cartao_desatualizado'},409
        if now-row['seen']>=24 and role not in ('portaria','revogado'):
            return {'ok':False,'error':'aparelho_offline'},409
        if role=='principal' and any(k!=key and r['role']=='principal' for k,r in ROLE_ROWS.items()):
            return {'ok':False,'error':'principal_ja_definido'},409
        if row['role']==role:return {'ok':True},200
        with PLAY_LOCK,REMOTE_LOCK:
            old=role_hash(role_token(key,row))
            remove=set(row.get('legacy',[]))|{old}
            if role in ('principal','reserva') and len(PLAY_RECEIVERS.keys()-remove)>=PLAY_MAX_RECEIVERS:
                return {'ok':False,'error':'limite_receptores'},409
            if role=='remote' and len(REMOTE_CONTROLLERS.keys()-remove)>=12:
                return {'ok':False,'error':'limite_controles'},409
            update=dict(row,role=role,rev=secrets.token_hex(12),legacy=[])
            # Persist the role before exposing an authorization. The playback files
            # contain token hashes; a partial disk write fails closed on next poll.
            ROLE_ROWS[key]=update
            try: role_save()
            except OSError:
                ROLE_ROWS[key]=row
                return {'ok':False,'error':'nao_salvou_funcao'},500
            for token_hash in remove:
                PLAY_RECEIVERS.pop(token_hash,None)
                REMOTE_CONTROLLERS.pop(token_hash,None)
            token_hash=role_hash(role_token(key,update))
            if role in ('principal','reserva'):
                PLAY_RECEIVERS[token_hash]={'id':secrets.token_hex(8),'name':row['name'],'seen':0,
                    'skip_seq':PLAY['seq'],'received_seq':0,'ack':None,'managed':key}
            elif role=='remote':
                REMOTE_CONTROLLERS[token_hash]={'name':row['name'],'created':int(now),'seen':0,'managed':key}
            play_save();remote_save()
            return {'ok':True},200


def play_valid_url(raw):
    from urllib.parse import urlparse
    if not isinstance(raw, str) or not (8 <= len(raw) <= 1500):
        return False
    try:
        u = urlparse(raw)
        if u.scheme != 'https' or not u.hostname or u.username or u.password or u.port:
            return False
        host = (u.hostname or '').lower().lstrip('www.')
        if host in ('youtube.com', 'music.youtube.com', 'youtube-nocookie.com', 'youtu.be'):
            return True
        # Direct media only: never turn general remote links into executable iframe content.
        return u.path.lower().endswith(('.mp3', '.mp4', '.m4a', '.webm', '.ogg', '.wav', '.aac'))
    except (ValueError, TypeError):
        return False

def play_is_youtube_url(raw):
    try:
        h = (urlparse(raw).hostname or '').lower()
        if h.startswith('www.'): h = h[4:]
        return h in ('youtube.com', 'music.youtube.com', 'youtube-nocookie.com', 'youtu.be')
    except (ValueError, TypeError):
        return False

def play_receiver_token(token):
    if not 30 <= len(token) <= 90: return None
    token_hash=role_hash(token)
    row=PLAY_RECEIVERS.get(token_hash)
    if row and row.get('managed') and not role_credential_current(token_hash,row['managed'],('principal','reserva')):
        return None
    return row

def play_receiver(headers):
    return play_receiver_token(str(headers.get('X-Playback-Token') or ''))

def play_authorized(headers):
    with PLAY_LOCK:
        return play_receiver(headers) is not None

def play_online(r, now):
    return now - r['seen'] < PLAY_TTL

def play_snapshot():
    with PLAY_LOCK:
        now=time.time()
        seq=PLAY['seq']
        command=PLAY['command'] or {}
        receivers=[]
        for r in PLAY_RECEIVERS.values():
            online=play_online(r,now)
            targeted=r['id'] in command.get('targets',())
            requested=r['id'] in command.get('expected',{})
            ack=r['ack'] if r['ack'] and r['ack']['seq']==seq else None
            accepted_states={'play':('reproduzindo',),'pause':('pausado',),'stop':('pronto',),
                             'restart':('reproduzindo','pausado'),'forward':('reproduzindo','pausado'),
                             'back':('reproduzindo','pausado')}
            if ack: phase='confirmado' if ack['status'] in accepted_states.get(command.get('command'),()) else 'erro'
            elif not online: phase='offline'
            elif not targeted: phase='pronto'
            elif r['skip_seq']>=seq: phase='reconectado'
            elif now>command.get('expires',0): phase='sem_confirmacao'
            elif r['received_seq']==seq: phase='recebido'
            else: phase='enviado'
            receivers.append({'id':r['id'],'name':r['name'],'online':online,
                              'phase':phase,'targeted':targeted,'requested':requested,'ack':ack})
        existing={x['id'] for x in receivers}
        for rid,name in command.get('expected',{}).items():
            if rid not in existing:
                receivers.append({'id':rid,'name':name,'online':False,'phase':'desvinculado',
                    'targeted':rid in command.get('targets',()),'requested':True,'ack':None})
        online=sum(1 for x in receivers if x['online'])
        targets=[x for x in receivers if x['targeted']]
        pending=any(x['phase'] in ('enviado','recebido') for x in targets)
        ack=None
        if targets and not pending and all(x['phase']=='confirmado' for x in targets):
            ack={'seq':seq,'status':targets[0]['ack']['status'],'detail':'Confirmado por todos os destinatários'}
        elif targets and not pending and any(x['phase']=='erro' for x in targets):
            ack={'seq':seq,'status':'erro','detail':'Pelo menos um receptor apresentou erro'}
        statuses=[r.get('runtime_status') or r['ack']['status'] for r in PLAY_RECEIVERS.values() if play_online(r,now)
                  and r['ack'] and r['skip_seq']<r['ack']['seq']]
        status='desconectado' if not online else ('aguardando_confirmacao' if pending else
               ('reproduzindo' if 'reproduzindo' in statuses else ('pausado' if 'pausado' in statuses else 'pronto')))
        return {'ok':True,'paired':bool(receivers),'online':bool(online),'device_name':'Playback espelhado',
                'receivers':receivers,'online_count':online,'max_receivers':PLAY_MAX_RECEIVERS,
                'seq':seq,'command':command.get('command'),'ack_seq':seq if ack else 0,'ack_result':ack,'status':status,
                'detail':f'{online} de {len(receivers)} receptores online',
                'media':PLAY['media'],'updated_at':PLAY['updated_at'],'pending':pending}

def play_next(headers, wait=0, since=-1):
    deadline=time.monotonic()+wait
    with PLAY_WAIT:
        first=play_receiver(headers)
        if first is None:return {'ok':False,'error':'unauthorized'},401
        rid=first['id']
        if wait and rid in PLAY_WAITERS:return {'ok':False,'error':'already_waiting'},409
        if wait: PLAY_WAITERS.add(rid)
        try:
            while True:
                r=play_receiver(headers)
                if not r or r['id']!=rid:return {'ok':False,'error':'unauthorized'},401
                now=time.time()
                r['seen']=now
                c=PLAY['command'] or {}
                if (r['id'] in c.get('targets',()) and now<=c.get('expires',0)
                    and max(r['skip_seq'],since)<PLAY['seq']
                    and (not r['ack'] or r['ack']['seq']!=PLAY['seq'])):
                    r['received_seq']=PLAY['seq']
                    cmd={k:c[k] for k in ('seq','command','media')}
                    cmd['expires_ms']=int(c['expires']*1000)
                    return {'ok':True,'command':cmd},200
                left=deadline-time.monotonic()
                if left<=0:return {'ok':True,'command':None},200
                PLAY_WAIT.wait(left)
        finally:
            if wait: PLAY_WAITERS.discard(rid)

def play_dispatch(command, media, receiver_headers=None):
    with PLAY_LOCK:
        if receiver_headers is not None and play_receiver(receiver_headers) is None:
            return {'ok':False,'error':'unauthorized'},401
        now=time.time()
        targets=[r['id'] for r in PLAY_RECEIVERS.values() if play_online(r,now)]
        if not targets: return {'ok':False,'error':'playback_offline'},503
        if command=='play' and not media and not PLAY['media']:
            return {'ok':False,'error':'no_media_selected'},409
        if media: PLAY['media']=media
        PLAY['seq']+=1
        seq=PLAY['seq']
        PLAY['command']={'seq':seq,'command':command,'media':PLAY['media'],
                         'targets':targets,'expected':{r['id']:r['name'] for r in PLAY_RECEIVERS.values()},
                         'expires':now+PLAY_COMMAND_TTL}
        PLAY['updated_at']=int(now)
        play_save()
        PLAY_WAIT.notify_all()
        return {'ok':True,'seq':seq,'accepted':True,'confirmed':False,'recipients':len(targets),'registered':len(PLAY_RECEIVERS)},200

PLAYBACK_PAGE = r'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#101827"><title>Stage Companion · Playback</title>
<style>html,body{margin:0;height:100%;background:#080f1b;color:#e8f0ff;font-family:Segoe UI,Arial,sans-serif}main{box-sizing:border-box;max-width:1100px;margin:auto;padding:20px}h1{font-size:22px}.box{background:#18253b;border:1px solid #304361;border-radius:16px;padding:17px;margin:12px 0}input{font:inherit;border:1px solid #63718c;background:#0c1627;color:#fff;padding:12px;border-radius:10px;max-width:220px}button{font:inherit;border:0;border-radius:10px;padding:12px 19px;background:#4d78dc;color:#fff;font-weight:700;cursor:pointer;margin:4px}.ghost{background:#31435f}.status{font-size:16px;line-height:1.5;color:#bfd3ef}#player{width:100%;aspect-ratio:16/9;max-height:65vh;background:#05070a;border-radius:12px;overflow:hidden}#player iframe,#player video,#player audio{width:100%;height:100%;border:0}#unlock{background:#22896d}.hint{font-size:13px;color:#a5bad7}.warn{color:#ffcf88}
/* HF6: receptor de Playback integrado na PWA; legado /playback preservado. */
html.scPlaybackEmbed,html.scPlaybackEmbed body{height:auto;min-height:100%;background:#101a2b}
html.scPlaybackEmbed main{padding:5px;max-width:none}
html.scPlaybackEmbed h1{display:none}
html.scPlaybackEmbed .box{padding:10px;margin:6px 0;border-radius:10px}
html.scPlaybackEmbed #player{display:none;background:transparent;aspect-ratio:auto;max-height:none;margin:5px 0 0}
html.scPlaybackEmbed[data-stage-media=audio] #player{display:block;height:54px}
html.scPlaybackEmbed[data-stage-media=video] #player{display:block;height:215px;min-height:200px}
html.scPlaybackEmbed #player iframe,html.scPlaybackEmbed #player video{min-height:200px}
html.scPlaybackEmbed #player audio{height:54px}
html.scPlaybackEmbed #workspace>.hint{display:none}
html.scPlaybackEmbed #workspace>.box{margin:0;padding:5px 7px}
html.scPlaybackEmbed #workspace .status{font-size:12px;margin:5px 0 0}
html.scPlaybackEmbed #workspace .hint{font-size:11px}
html.scPlaybackEmbed #unlock{padding:6px 9px;font-size:12px;margin:1px}
html.scPlaybackEmbed #pairBox p{margin:5px 0}
html.scPlaybackEmbed #pairBox{margin:0}
html.scPlaybackEmbed button{padding:8px 10px;font-size:13px}
html.scPlaybackEmbed input{max-width:150px;padding:8px;font-size:14px}
html.scPlaybackEmbed .hint{font-size:11px}
/* HF12: receiver keeps the YouTube player visible and removes nested overflow. */
html.scPlaybackEmbed,html.scPlaybackEmbed body{overflow:hidden!important}
html.scPlaybackEmbed main{padding:0!important;margin:0!important}
html.scPlaybackEmbed #workspace>.box{display:none!important}
html.scPlaybackEmbed[data-gesture-needed="yes"] #workspace>.box{display:block!important}
#unlock[hidden]{display:none!important}
html[data-stage-media=audio] #player{height:58px;max-height:none;aspect-ratio:auto;background:transparent}
html[data-stage-media=idle] #player{display:none}
html[data-stage-media=unlock] #player{display:none}
html.scPlaybackEmbed[data-stage-media=video] #player{height:210px!important;min-height:200px!important;margin:0!important;max-height:none!important}
html.scPlaybackEmbed[data-stage-media=video] #player iframe{height:210px!important;min-height:200px!important}
html.scPlaybackEmbed[data-stage-media=video] #player video{height:210px!important;min-height:200px!important}
html.scPlaybackEmbed[data-stage-media=pair] #pairBox{margin:0;padding:7px}
/* HF15: PC Playback never reserves a large panel in the chat message list.
   YouTube stays VISIBLE in a dedicated receiver surface, never hidden while active. */
body>.teamPlaybackInline[hidden]{display:none!important}
body>.teamPlaybackInline{box-sizing:border-box!important;position:fixed!important;z-index:9998!important;right:12px!important;bottom:12px!important;left:auto!important;top:auto!important;transform:none!important;background:#15253c!important;border:1px solid #44618a!important;border-radius:13px!important;padding:7px!important;width:252px!important;max-width:calc(100vw - 24px)!important;max-height:none!important;overflow:visible!important;box-shadow:0 8px 28px rgba(0,0,0,.35)!important;margin:0!important}
body>.teamPlaybackInline .teamPlaybackHeader{font-size:11px!important;margin:0!important}
body>.teamPlaybackInline .teamPlaybackSmallLabel,body>.teamPlaybackInline .teamPlaybackHint{display:none!important}
body>.teamPlaybackInline .teamPlaybackFrame{display:block!important;width:100%!important;height:2px!important;min-height:0!important;max-height:none!important;border:0!important;opacity:1!important}
body>.teamPlaybackInline[data-media=audio],body>.teamPlaybackInline[data-media=idle]{width:194px!important;padding:5px 8px!important}
body>.teamPlaybackInline[data-media=pair],body>.teamPlaybackInline[data-media=unlock]{width:min(420px,calc(100vw - 24px))!important;padding:12px!important}
body>.teamPlaybackInline[data-media=pair] .teamPlaybackFrame{height:180px!important}
body>.teamPlaybackInline[data-media=unlock] .teamPlaybackFrame{height:145px!important}
body>.teamPlaybackInline[data-media=video]{width:min(460px,calc(100vw - 24px))!important;bottom:16px!important;padding:10px!important}
body>.teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:300px!important;min-height:250px!important}
body>.teamPlaybackInline[data-media=video] .teamPlaybackSmallLabel{display:inline!important}
@media(max-width:600px){body>.teamPlaybackInline[data-media=video]{width:calc(100vw - 20px)!important;right:10px!important;bottom:10px!important}body>.teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:260px!important;min-height:240px!important}}
</style><script>if(new URLSearchParams(location.search).has("embedded"))document.documentElement.classList.add("scPlaybackEmbed");</script></head><body><main><h1>Stage Companion · PC Playback</h1><div class="box" id="pairBox"><strong>Vincular PC Playback (receptor)</strong><p class="hint">No plugin, abra Controles Remotos e gere o código do receptor. Não use o código de controle remoto.</p><input id="receiverName" maxlength="48" placeholder="Ex.: Principal ou Reserva 1" aria-label="Nome deste receptor"><input id="code" autocomplete="off" inputmode="numeric" maxlength="6" placeholder="Código de 6 dígitos"><button id="pair">Conectar PC Playback</button><div class="status" id="pairStatus"></div></div><div id="workspace" style="display:none"><div class="box"><button id="unlock" hidden>Autorizar reprodução neste PC</button><span class="hint">Use este botão somente se o navegador bloquear o áudio.</span><p class="status" id="state">Aguardando comando do operador…</p></div><div id="player"></div><p class="hint">Somente o plugin e o EXE autorizados controlam Play, Pausar e navegação. A reprodução pode ser bloqueada pelas políticas do navegador ou do YouTube; nesse caso, o operador recebe a falha.</p></div></main>
<script>
(function(){'use strict';var $=function(i){return document.getElementById(i)},token='',verifying=false,seq=0,current='',media=null,yt=null,ytReady=false,pending=null,busy=false,blockedCommand=null,pollBusy=false,playCommandAt=0;
function req(method,path,data,cb){var x=new XMLHttpRequest();x.open(method,path,true);x.timeout=8500;if(token)x.setRequestHeader('X-Playback-Token',token);if(data)x.setRequestHeader('Content-Type','application/json');x.onload=function(){var j={};try{j=JSON.parse(x.responseText||'{}')}catch(e){}cb(x.status>=200&&x.status<300&&j.ok,j)};x.onerror=function(){cb(false,{error:'network'})};x.ontimeout=function(){cb(false,{error:'timeout'})};x.send(data?JSON.stringify(data):null)}
function label(v){$('state').textContent=v}
function layout(v){
 var visual=v==='youtube'||v==='video'?'video':(v==='audio'?'audio':(v==='pair'?'pair':(v==='unlock'?'unlock':'idle')));
 document.documentElement.setAttribute('data-stage-media',visual);
 if(window.parent===window)return;
 try{window.parent.postMessage({stageCompanionPlaybackLayout:1,mode:visual},location.origin)}catch(e){}
}
function ack(n,status,detail){req('POST','/api/playback/ack',{seq:n,status:status,detail:String(detail||'').slice(0,180)},function(ok,j){if(!ok)label('Falha de confirmação: '+(j.error||'rede'))})}
function needGesture(c,reason){blockedCommand=c||null;$('unlock').hidden=false;document.documentElement.setAttribute('data-gesture-needed','yes');label('O navegador bloqueou a reprodução. Toque em Autorizar reprodução neste PC. '+String(reason||''));if(!yt&&(!media||media.tagName==='AUDIO'))layout('unlock')}
function clearGesture(){blockedCommand=null;$('unlock').hidden=true;document.documentElement.removeAttribute('data-gesture-needed');if(!yt)layout(media?(media.tagName==='AUDIO'?'audio':'video'):'idle')}
function youtubeId(url){try{var u=new URL(url),h=u.hostname.toLowerCase().replace(/^www\./,'');var id='';if(h==='youtu.be')id=u.pathname.split('/')[1]||'';else if(h==='youtube.com'||h==='music.youtube.com'||h==='youtube-nocookie.com'){var p=u.pathname.split('/');id=['shorts','live','embed'].indexOf(p[1])>=0?p[2]||'':u.searchParams.get('v')||''}return /^[A-Za-z0-9_-]{11}$/.test(id)?id:''}catch(e){return ''}}
function ensureYt(cb){if(window.YT&&YT.Player){cb();return}var start=Date.now();(function wait(){if(window.YT&&YT.Player){cb();return}if(Date.now()-start>10000){label('YouTube não respondeu.');if(pending){ack(pending.seq,'erro','youtube_api_indisponivel');pending=null}return}setTimeout(wait,180)})();if(!document.getElementById('ytapi')){var s=document.createElement('script');s.id='ytapi';s.src='https://www.youtube.com/iframe_api';document.head.appendChild(s)}}
function destroy(){try{if(yt){yt.destroy();yt=null}}catch(e){}var old=$('player');old.textContent='';ytReady=false;layout('idle')}
function mount(url,source,mime,cb){destroy();current=source+':'+url;media=null;var isAudio=/^audio\//i.test(mime||'')||(!/^video\//i.test(mime||'')&&/\.(mp3|m4a|ogg|wav|aac|flac|opus)(?:[?#]|$)/i.test(url));layout(source==='youtube'?'video':(isAudio?'audio':'video'));if(source==='youtube'){var id=youtubeId(url);if(!id){cb(false,'link_youtube_invalido');return}ensureYt(function(){var frame=document.createElement('div');frame.id='stageYT';$('player').appendChild(frame);yt=new YT.Player('stageYT',{height:'100%',width:'100%',videoId:id,playerVars:{playsinline:1,autoplay:0,controls:1,rel:0},events:{onReady:function(){ytReady=true;cb(true)},onError:function(e){if(pending){ack(pending.seq,'erro','youtube_'+e.data);pending=null}},onStateChange:function(e){if(e.data===YT.PlayerState.PLAYING){clearGesture();layout('video');if(pending&&pending.command==='play'){ack(pending.seq,'reproduzindo','youtube');pending=null;}label('▶ Reproduzindo');}if(e.data===YT.PlayerState.PAUSED){if(pending&&pending.command==='pause'){ack(pending.seq,'pausado','youtube');pending=null;}label('⏸ Pausado')}if(e.data===YT.PlayerState.ENDED){ack(seq,'pausado','fim_da_midia');label('Mídia concluída')}}}})});return}
var v=document.createElement(isAudio?'audio':'video');v.controls=true;v.preload='metadata';v.playsInline=true;v.src=url;v.onplaying=function(){clearGesture();if(pending&&pending.command==='play'){ack(pending.seq,'reproduzindo','html5');pending=null}label('▶ Reproduzindo')};v.onpause=function(){if(pending&&pending.command==='pause'){ack(pending.seq,'pausado','html5');pending=null}label('⏸ Pausado')};v.onended=function(){ack(seq,'pausado','fim_da_midia');label('Mídia concluída')};v.onerror=function(){if(pending){ack(pending.seq,'erro','arquivo_nao_disponivel');pending=null}label('Arquivo não pôde ser carregado.')};$('player').appendChild(v);media=v;cb(true)}
function execute(c){
playCommandAt=Date.now();
var source=c.media&&c.media.kind||'',url=c.media&&c.media.url||'';if(source==='file'&&c.media.sha)url='/api/playback/file/'+c.media.sha+'?token='+encodeURIComponent(token);
var key=source+':'+url;function control(ok){if(!ok)return;try{if(c.command==='play'){
 pending={seq:c.seq,command:'play'};label('Iniciando reprodução…');if(yt){yt.playVideo();setTimeout(function(){if(pending&&pending.seq===c.seq){var st=yt.getPlayerState();if(st!==YT.PlayerState.PLAYING){ack(c.seq,'erro','navegador_bloqueou_play');pending=null;needGesture(c,'YouTube')}}},2200)}else if(media){var p=media.play();if(p&&p.catch)p.catch(function(e){if(pending&&pending.seq===c.seq){ack(c.seq,'erro',e.name||'play_blocked');pending=null;needGesture(c,e.name)}})}
 }else{var delta=c.command==='forward'?10:c.command==='back'?(-10):0;if(yt){if(c.command==='stop'){yt.pauseVideo();yt.seekTo(0,true);ack(c.seq,'pausado','stop');label('■ Parado');return}else if(c.command==='pause'){if(yt.getPlayerState()===YT.PlayerState.PAUSED){ack(c.seq,'pausado','youtube');label('⏸ Pausado');return}pending={seq:c.seq,command:'pause'};yt.pauseVideo();setTimeout(function(){if(pending&&pending.seq===c.seq){ack(c.seq,'erro','pause_nao_confirmado');pending=null}},2200);return}else if(c.command==='restart')yt.seekTo(0,true);else yt.seekTo(Math.max(0,yt.getCurrentTime()+delta),true)}else if(media){if(c.command==='stop'){media.pause();media.currentTime=0;ack(c.seq,'pausado','stop');label('■ Parado');return}else if(c.command==='pause'){if(media.paused){ack(c.seq,'pausado','html5');label('⏸ Pausado');return}pending={seq:c.seq,command:'pause'};media.pause();return}else if(c.command==='restart')media.currentTime=0;else media.currentTime=Math.max(0,media.currentTime+delta)}var running=yt?yt.getPlayerState()===YT.PlayerState.PLAYING:!!(media&&!media.paused);ack(c.seq,running?'reproduzindo':'pausado',c.command);label((running?'▶ Reproduzindo · ':'⏸ Pausado · ')+c.command)}
 }catch(e){ack(c.seq,'erro',String(e));pending=null;label('Erro: '+e.message)}}
 if(c.command==='stop'||c.command==='restart'){
  pending=null;clearGesture();
  var rewind=c.command==='restart',doneLabel=rewind?'↤ No início · pronto para dar Play':'■ Parado';
  function stopped(){ack(c.seq,'pausado',rewind?'restart':'stop');label(doneLabel)}
  function stopFailed(){ack(c.seq,'erro',rewind?'inicio_nao_confirmado':'stop_nao_confirmado');label(rewind?'Início não confirmado':'Parada não confirmada')}
  try{if(yt){var target=yt;target.pauseVideo();target.seekTo(0,true);var until=Date.now()+2200;
   (function confirmStop(){if(seq!==c.seq||yt!==target)return;
    try{var state=target.getPlayerState(),pos=Number(target.getCurrentTime());
     if((state===YT.PlayerState.PAUSED||state===YT.PlayerState.CUED||state===YT.PlayerState.UNSTARTED||state===YT.PlayerState.ENDED)&&isFinite(pos)&&pos<1.5){stopped();return}}catch(e){}
    if(Date.now()<until)setTimeout(confirmStop,75);else stopFailed();})();
  }else if(media){media.pause();if(media.readyState>=1)media.currentTime=0;
   if(media.paused)stopped();else stopFailed();
  }else if(rewind)stopFailed();else{ack(c.seq,'pausado','stop_sem_midia_ativa');label(doneLabel)}
  }catch(e){stopFailed()}return;
 }
 if(c.command==='play'&&source&&url&&current!==key)mount(url,source,c.media&&c.media.mime||'',function(ok){if(seq===c.seq)control(ok)});else control(true);
}
var retryPollTimer=0,serverClockOffset=null;
function retryPoll(){clearTimeout(retryPollTimer);retryPollTimer=setTimeout(poll,1000)}
function poll(){
 if(!token||verifying||pollBusy)return;
 clearTimeout(retryPollTimer);pollBusy=true;
 req('GET','/api/playback/next?wait=4&since='+encodeURIComponent(seq),null,function(ok,j){
  pollBusy=false;
  if(!ok){
   if(j.error==='unauthorized'){
    destroy();token='';localStorage.removeItem('sc_playback_token');$('workspace').style.display='none';$('pairBox').style.display='block';layout('pair');
   }else{if(j.error!=='already_waiting')label('Conexão temporariamente indisponível');retryPoll()}
   return
  }
  if(j.command&&Number(j.command.seq)>seq){
   seq=Number(j.command.seq);
   if(serverClockOffset!==null&&j.command.expires_ms&&Date.now()+serverClockOffset>j.command.expires_ms){
    // A resposta pode ficar na fila do navegador enquanto a janela está congelada.
    ack(seq,'erro','comando_expirou_no_navegador');label('Comando expirou antes da execução.');
   }else execute(j.command);
  }
  poll();
 });
}
function paired(t){
 token=t;localStorage.setItem('sc_playback_token',t);
 $('pairBox').style.display='none';$('workspace').style.display='block';layout('idle');
 label('PC Playback conectado. Aguardando comando remoto.');
 // HF15: no preemptive audio prompt; request a user gesture only after browser blocks play.
 verifying=true;
 var helloAt=Date.now();
 req('POST','/api/playback/hello',{},function(ok,j){
  verifying=false;
  if(ok&&Number.isFinite(j.server_now_ms))serverClockOffset=j.server_now_ms-(helloAt+Date.now())/2;
  if(!ok&&j.error==='unauthorized'){
   destroy();token='';localStorage.removeItem('sc_playback_token');
   $('workspace').style.display='none';$('pairBox').style.display='block';layout('pair');return
  }
  if(!ok)label('Reconexao temporariamente indisponivel; tentando novamente.');
  poll();
 });
}
$('pair').onclick=function(){var code=$('code').value.trim();req('POST','/api/playback/pair',{code:code,name:$('receiverName').value},function(ok,j){if(!ok){$('pairStatus').textContent=j.error==='receiver_in_use'?'Já existe um receptor ativo. Desative-o primeiro.':(j.error==='receiver_limit'?'Limite de dois receptores. Desative um e gere outro código.':j.error==='rate_limited'?'Muitas tentativas. Aguarde.':(j.error==='invalid_pair_code'?'Código de receptor inválido ou expirado.':'Não foi possível conectar ao servidor.'));return}$('code').value='';paired(j.token)})};
$('unlock').onclick=function(){var retry=blockedCommand;clearGesture();label('Autorização solicitada.');if(retry)execute(retry);else label('Pronto. Aguardando o operador.');};
var saved=localStorage.getItem('sc_playback_token');if(saved)paired(saved);else layout('pair');
window.addEventListener('online',poll);window.addEventListener('pageshow',poll);
document.addEventListener('visibilitychange',function(){if(!document.hidden)poll()});
})();
</script></body></html>'''

REPLICA_SCHEMA = 1
REPLICA_PHASE = "RP1-control-hf3k"
LOCK = threading.RLock()
# R18: registry of independent Stage Companion PCs. A heartbeat expires after 15 s.
clients = {}
CLIENT_TTL = 15

# R18.6-HF6: registry of authenticated PWA sessions.
# The public PWA already calls /api/status every 2.5 s; that request acts as a
# heartbeat without adding extra traffic or changing the PWA protocol.
pwa_clients = {}
PWA_CLIENT_TTL = 30

last_pc = 0.0  # compatibility with R16 status/legacy clients
pc_name = ""
last_command = "---"
processed_total = 0
sessions = {}
failures = {}
queue = []
next_id = 1
completions = {}
replica_state = {
    "schema": REPLICA_SCHEMA,
    "revision": 0,
    "events": [],
    "acks": {},
    "updated_at": 0,
}


def now():
    return int(time.time())


def _client_id(v):
    s = clean(v, 96)
    return s if s else ""


def active_clients():
    t = time.time()
    out = {}
    for cid, info in list(clients.items()):
        try:
            seen = float(info.get("last_seen", 0))
        except Exception:
            seen = 0
        if t - seen < CLIENT_TTL:
            out[cid] = info
    return out


def modern_clients():
    return {cid: info for cid, info in active_clients().items() if info.get("modern")}


def _safe_lan_host(value):
    s = clean(value, 80)
    try:
        ip = ipaddress.ip_address(s)
    except Exception:
        return ""
    if ip.version != 4 or ip.is_loopback or ip.is_link_local:
        return ""
    private_nets = (
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("172.16.0.0/12"),
        ipaddress.ip_network("192.168.0.0/16"),
    )
    return s if any(ip in net for net in private_nets) else ""


def active_local_fallbacks():
    """Return only live LAN endpoints announced by active Windows EXEs."""
    t = time.time()
    out = []
    seen = set()
    items = list(active_clients().items())
    items.sort(key=lambda item: float(item[1].get("last_seen", 0) or 0), reverse=True)
    for cid, info in items:
        host = _safe_lan_host(info.get("lan_host", ""))
        try:
            port = int(info.get("lan_port", 8090) or 8090)
        except Exception:
            port = 8090
        if not host or port < 1 or port > 65535:
            continue
        key = (host, port)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "client_id": clean(cid, 96),
            "name": clean(info.get("name"), 80) or "PC S-Present",
            "host": host,
            "port": port,
            "url": "http://{}:{}/".format(host, port),
            "last_seen_seconds": max(0, int(t - float(info.get("last_seen", t) or t))),
        })
    return out


def _pwa_client_id(headers):
    """Return a non-reversible id for one authenticated PWA session."""
    auth = headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return ""
    token = auth[7:].strip()
    if not token:
        return ""
    return hashlib.sha256(("pwa|" + token).encode("utf-8")).hexdigest()[:24]


def _forwarded_ip(headers):
    """Best-effort original client IP supplied by the reverse proxy."""
    value = clean(headers.get("X-Forwarded-For", ""), 180)
    if value:
        value = clean(value.split(",", 1)[0], 64)
    if not value:
        value = clean(headers.get("X-Real-IP", ""), 64)
    return value


def _pwa_device_label(user_agent):
    """Short human-readable device/browser label; no fingerprinting fields."""
    ua = str(user_agent or "")
    device = "PWA"
    m = re.search(r"Android\s+[^;\)]+;\s*([^;\)]+)", ua, re.I)
    if m:
        model = clean(re.sub(r"\s+Build/.*$", "", m.group(1), flags=re.I), 48)
        device = "Android" + ((" " + model) if model and model.lower() not in ("wv", "mobile") else "")
    elif re.search(r"iPad", ua, re.I):
        device = "iPad"
    elif re.search(r"iPhone", ua, re.I):
        device = "iPhone"
    elif re.search(r"Windows", ua, re.I):
        device = "Windows"
    elif re.search(r"Macintosh|Mac OS X", ua, re.I):
        device = "macOS"
    elif re.search(r"Linux", ua, re.I):
        device = "Linux"

    browser = ""
    if "SamsungBrowser/" in ua:
        browser = "Samsung Internet"
    elif "Edg/" in ua or "Edge/" in ua:
        browser = "Edge"
    elif "Firefox/" in ua:
        browser = "Firefox"
    elif "Chrome/" in ua or "CriOS/" in ua:
        browser = "Chrome"
    elif "Safari/" in ua and "Chrome/" not in ua:
        browser = "Safari"
    return clean(device + ((" / " + browser) if browser else ""), 80)


def track_pwa_client(headers):
    """Refresh one PWA heartbeat. Caller may already hold LOCK (RLock)."""
    cid = _pwa_client_id(headers)
    if not cid:
        return ""
    t = time.time()
    previous = pwa_clients.get(cid, {})
    pwa_clients[cid] = {
        "first_seen": float(previous.get("first_seen", t) or t),
        "last_seen": t,
        "user_agent": clean(headers.get("User-Agent", ""), 180),
        "ip": _forwarded_ip(headers),
    }
    return cid


def active_pwa_clients():
    """Return authenticated PWA sessions seen in the last PWA_CLIENT_TTL seconds."""
    t = time.time()
    out = {}
    stale = []
    for cid, info in list(pwa_clients.items()):
        try:
            seen = float(info.get("last_seen", 0))
        except Exception:
            seen = 0
        if t - seen < PWA_CLIENT_TTL:
            out[cid] = info
        else:
            stale.append(cid)
    for cid in stale:
        pwa_clients.pop(cid, None)
    return out


def client_snapshot():
    """Detailed active-client view for authenticated diagnostics."""
    t = time.time()
    pwa_online = active_pwa_clients()
    pc_online_now = active_clients()

    pwa_items = []
    for cid, info in sorted(pwa_online.items(), key=lambda x: float(x[1].get("first_seen", 0) or 0)):
        seen = float(info.get("last_seen", 0) or 0)
        first = float(info.get("first_seen", seen) or seen)
        pwa_items.append({
            "id": cid[:8],
            "label": _pwa_device_label(info.get("user_agent", "")),
            "last_seen_seconds": max(0, int(t - seen)),
            "online_seconds": max(0, int(t - first)),
            "ip": clean(info.get("ip", ""), 64),
        })

    pc_items = []
    for cid, info in sorted(pc_online_now.items(), key=lambda x: (clean(x[1].get("name"), 80).lower(), x[0])):
        seen = float(info.get("last_seen", 0) or 0)
        host = _safe_lan_host(info.get("lan_host", ""))
        try:
            port = int(info.get("lan_port", 8090) or 8090)
        except Exception:
            port = 8090
        pc_items.append({
            "id": clean(cid, 24),
            "name": clean(info.get("name"), 80) or "PC S-Present",
            "version": clean(info.get("version"), 32),
            "last_seen_seconds": max(0, int(t - seen)),
            "modern": bool(info.get("modern")),
            "lan_host": host,
            "lan_port": port if host else 0,
            "local_url": ("http://{}:{}/".format(host, port) if host else ""),
        })

    return {
        "pwa_count": len(pwa_items),
        "pc_count": len(pc_items),
        "total_count": len(pwa_items) + len(pc_items),
        "pwa": pwa_items,
        "pcs": pc_items,
    }


def pc_online():
    return bool(active_clients()) or (time.time() - last_pc < 12)


def clean(v, n):
    s = "" if v is None else " ".join(str(v).strip().split())
    return s[:n]


def as_bool(v, default=False):
    if isinstance(v, bool):
        return v
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return bool(v)
    return str(v).strip().lower() in ("1", "true", "yes", "sim", "on")


def _replica_sanitize_state(value):
    value = value if isinstance(value, dict) else {}
    try:
        revision = max(0, int(value.get("revision", 0)))
    except Exception:
        revision = 0
    events = value.get("events", [])
    if not isinstance(events, list):
        events = []
    events = [x for x in events[-256:] if isinstance(x, dict)]
    acks = value.get("acks", {})
    if not isinstance(acks, dict):
        acks = {}
    clean_acks = {}
    for cid, raw in list(acks.items())[:200]:
        cid = _client_id(cid)
        if not cid or not isinstance(raw, dict):
            continue
        try:
            crev = max(0, int(raw.get("revision", 0)))
        except Exception:
            crev = 0
        clean_acks[cid] = {
            "revision": crev,
            "event_id": clean(raw.get("event_id"), 96),
            "status": clean(raw.get("status"), 32) or "unknown",
            "name": clean(raw.get("name"), 80),
            "updated_at": max(0, int(raw.get("updated_at", 0) or 0)),
        }
    return {
        "schema": REPLICA_SCHEMA,
        "revision": revision,
        "events": events,
        "acks": clean_acks,
        "updated_at": max(0, int(value.get("updated_at", 0) or 0)),
    }


def load_replica_state():
    global replica_state
    try:
        if REPLICA_STATE_FILE.exists():
            replica_state = _replica_sanitize_state(json.loads(REPLICA_STATE_FILE.read_text(encoding="utf-8")))
        else:
            replica_state = _replica_sanitize_state(replica_state)
            save_replica_state()
    except Exception as e:
        print("Aviso replica RP1:", e)
        replica_state = _replica_sanitize_state({})


def save_replica_state():
    tmp = REPLICA_STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(replica_state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(REPLICA_STATE_FILE))


def replica_status_snapshot(client_id=""):
    online = active_clients()
    server_revision = int(replica_state.get("revision", 0) or 0)
    acks = replica_state.get("acks", {}) if isinstance(replica_state.get("acks", {}), dict) else {}
    pcs = []
    synced = 0
    for cid, info in sorted(online.items(), key=lambda x: (clean(x[1].get("name"), 80).lower(), x[0])):
        ack = acks.get(cid, {}) if isinstance(acks.get(cid, {}), dict) else {}
        try:
            revision = max(0, int(ack.get("revision", 0)))
        except Exception:
            revision = 0
        is_synced = revision == server_revision
        if is_synced:
            synced += 1
        pcs.append({
            "client_id": clean(cid, 96),
            "name": clean(info.get("name"), 80) or "PC S-Present",
            "client_version": clean(info.get("version"), 32),
            "revision": revision,
            "server_revision": server_revision,
            "synced": is_synced,
            "ack_status": clean(ack.get("status"), 32) or ("synced" if is_synced else "pending"),
            "event_id": clean(ack.get("event_id"), 96),
        })
    own = None
    if client_id:
        own = next((x for x in pcs if x.get("client_id") == client_id), None)
    return {
        "ok": True,
        "schema": REPLICA_SCHEMA,
        "phase": REPLICA_PHASE,
        "apply_enabled": False,
        "server_revision": server_revision,
        "events_retained": len(replica_state.get("events", [])),
        "pcs_online": len(pcs),
        "pcs_synced": synced,
        "pcs": pcs,
        "client": own,
        "updated_at": int(replica_state.get("updated_at", 0) or 0),
    }



def replica_shared_versions():
    """Versions of the shared logical state already maintained by the server."""
    return {
        "drafts_version": int(SHARED_DRAFTS.get("version", 0) or 0),
        "presets_version": int(SHARED_PRESETS.get("version", 0) or 0),
        "public_config_version": int(PUBLIC_CFG.get("version", 0) or 0),
    }


def schedule_stage_restart():
    """Schedule the external Termux restart helper and return immediately."""
    home = Path.home()
    script = home / "stage-restart.sh"
    bash = Path("/data/data/com.termux/files/usr/bin/bash")
    if not bash.exists():
        bash = Path("/system/bin/sh")
    if not script.exists():
        raise FileNotFoundError("stage-restart.sh nao encontrado em $HOME")
    log_path = home / "stage-admin-restart.log"
    logf = open(str(log_path), "ab", buffering=0)
    try:
        # A helper process survives this HTTP server, waits for the response to
        # leave the socket, then executes the validated local restart script.
        cmd = [str(bash), "-lc", 'sleep 1; exec "$HOME/stage-restart.sh"']
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=logf,
            stderr=subprocess.STDOUT,
            close_fds=True,
            start_new_session=True,
        )
    finally:
        logf.close()
    return str(log_path)

def loadq():
    global queue, next_id, processed_total, last_command
    if not QFILE.exists():
        return
    try:
        d = json.loads(QFILE.read_text(encoding="utf-8"))
        queue = d.get("queue", []) if isinstance(d.get("queue", []), list) else []
        # Commands left by R16 are migrated to a legacy single-consumer delivery.
        for c in queue:
            if not isinstance(c, dict):
                continue
            if "deliveries" not in c:
                state = c.get("state", "queued")
                c["targets"] = ["legacy"]
                c["deliveries"] = {"legacy": {
                    "state": "queued" if state not in ("acked", "failed") else state,
                    "delivered_at": c.get("delivered_at"),
                    "delivery_count": int(c.get("delivery_count", 0) or 0),
                }}
        next_id = int(d.get("next_id", 1))
        processed_total = int(d.get("processed_total", 0))
        last_command = d.get("last_command", "---")
    except Exception as e:
        print("Aviso fila:", e)


def saveq():
    d = {
        "queue": queue,
        "next_id": next_id,
        "processed_total": processed_total,
        "last_command": last_command,
    }
    t = QFILE.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(t), str(QFILE))


def _b64e(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64d(text):
    text = str(text or "")
    text += "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode(text.encode("ascii"))


def volunteer_invite_token():
    mac = hmac.new(PC_TOKEN.encode("utf-8"), b"StageCompanion-Volunteer-R12", hashlib.sha256).digest()
    return _b64e(mac)


INVITE_TOKEN = volunteer_invite_token()


def make_session():
    payload = {
        "v": 1,
        "exp": int(time.time()) + PERSIST_TTL,
        "nonce": secrets.token_urlsafe(12),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64e(raw)
    sig = _b64e(hmac.new(AUTH_KEY, body.encode("ascii"), hashlib.sha256).digest())
    return body + "." + sig


def verify_session(token):
    try:
        body, sig = token.split(".", 1)
        expected = _b64e(hmac.new(AUTH_KEY, body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return False
        payload = json.loads(_b64d(body).decode("utf-8"))
        return int(payload.get("v", 0)) == 1 and int(payload.get("exp", 0)) >= int(time.time())
    except Exception:
        return False


def sess(headers):
    a = headers.get("Authorization", "")
    if not a.startswith("Bearer "):
        return None
    token = a[7:].strip()

    # Sessão assinada: continua válida depois de reiniciar o Samsung/Termux.
    if verify_session(token):
        return token

    # Compatibilidade com uma sessão antiga criada antes desta revisão enquanto
    # o mesmo processo ainda estiver ativo.
    exp = sessions.get(token)
    if not exp or exp < time.time():
        sessions.pop(token, None)
        return None
    return token


def limited(ip):
    t = time.time()
    a = [x for x in failures.get(ip, []) if t - x < 60]
    failures[ip] = a
    return len(a) >= 5


def fail(ip):
    failures.setdefault(ip, []).append(time.time())


def clean_names(values, limit, max_items):
    if not isinstance(values, list):
        return []
    out = []
    for value in values[:max_items]:
        name = clean(value, limit)
        if name:
            out.append(name)
    return out


def validate(d):
    typ = clean(d.get("type"), 30)
    data = d.get("data") or {}
    if not isinstance(data, dict):
        return None, "data_invalid"
    if typ == "visitor":
        name = clean(data.get("name"), 80)
        return ({"type": typ, "data": {"name": name}}, None) if name else (None, "name_required")
    if typ == "worship":
        name = clean(data.get("name"), 80)
        hymn = clean(data.get("hymn"), 160)
        artist = clean(data.get("artist"), 160)
        if not name:
            return None, "name_required"
        if not hymn:
            return None, "hymn_required"
        return {"type": typ, "data": {"name": name, "hymn": hymn, "artist": artist}}, None
    if typ == "visitor_list":
        names = clean_names(data.get("names"), 80, 40)
        return ({"type": typ, "data": {"names": names}}, None) if names else (None, "names_required")
    if typ == "worship_list":
        items = sanitize_worship_items(data.get("items", []))
        names = clean_names(data.get("names"), 80, 30)
        if items:
            names = [x["name"] for x in items]
        if not names:
            return None, "names_required"
        return {"type": typ, "data": {"names": names, "items": items}}, None
    if typ == "notices_clear":
        return {"type": typ, "data": {}}, None
    if typ in ("alert", "message"):
        txt = clean(data.get("text"), 300 if typ == "alert" else 500)
        if not txt:
            return None, "text_required"
        return {"type": typ, "data": {"text": txt, "flash": as_bool(data.get("flash"), False)}}, None
    if typ == "vehicle":
        plate = clean(data.get("plate"), 16).upper()
        if not plate:
            return None, "plate_required"
        return {
            "type": typ,
            "data": {
                "plate": plate,
                "model": clean(data.get("model"), 50).upper(),
                "color": clean(data.get("color"), 30).upper(),
                "problem": clean(data.get("problem"), 200),
                "flash": as_bool(data.get("flash"), True),
            },
        }, None
    if typ == "attention":
        kind = clean(data.get("kind"), 20).lower()
        if kind not in ("alert", "visitors", "worship", "all"):
            kind = "all"
        return {"type": typ, "data": {"kind": kind}}, None
    if typ == "harpa_add":
        raw = data.get("numbers", [])
        if not isinstance(raw, list):
            return None, "numbers_invalid"
        out = []
        seen = set()
        for value in raw[:12]:
            digits = "".join(ch for ch in str(value or "") if ch.isdigit()).lstrip("0")
            if not digits:
                continue
            try:
                n = int(digits)
            except Exception:
                continue
            if n < 1 or n > 9999:
                continue
            key = str(n)
            if key not in seen:
                seen.add(key)
                out.append(key)
        if not out:
            return None, "numbers_required"
        return {"type": typ, "data": {"numbers": out}}, None
    if typ == "harpa_played":
        guid = clean(data.get("guid"), 96)
        if not guid:
            return None, "guid_required"
        return {"type": typ, "data": {
            "guid": guid,
            "number": clean(data.get("number"), 8),
            "title": clean(data.get("title"), 180),
        }}, None
    if typ == "visibility":
        return {"type": typ, "data": {"active": as_bool(data.get("active"), False)}}, None
    if typ in ("welcome_present", "welcome_hide"):
        return {"type": typ, "data": {}}, None
    if typ == "visitor_reset":
        return {"type": typ, "data": {"source": clean(data.get("source"), 40) or "plugin"}}, None
    return None, "type_invalid"


def enqueue_command(command_type, data, targets=None, event_id=""):
    """Queue one command for selected modern clients. Caller holds LOCK."""
    global next_id, last_command
    online = active_clients()
    modern = {cid: info for cid, info in online.items() if info.get("modern")}
    if targets is None:
        targets = sorted(modern.keys())
    else:
        targets = [cid for cid in targets if cid in modern]
    if not targets:
        return None
    if len(queue) >= MAX_QUEUE:
        raise RuntimeError("queue_full")
    deliveries = {tid: {"state": "queued", "delivered_at": None, "delivery_count": 0} for tid in targets}
    c = {
        "id": next_id,
        "event_id": clean(event_id, 96),
        "type": command_type,
        "data": data,
        "created": now(),
        "targets": targets,
        "deliveries": deliveries,
    }
    next_id += 1
    queue.append(c)
    last_command = c["type"]
    saveq()
    return c


DEFAULT_PUBLIC_CFG = {
    "churchName": CHURCH_NAME,
    "alertPresets": [clean(x, 120) for x in ALERT_PRESETS if clean(x, 120)],
    "messagePresets": [clean(x, 120) for x in MESSAGE_PRESETS if clean(x, 120)],
    "backgroundDataUrl": "",
    "backgroundUrl": "",
    "backgroundHash": "",
    "backgroundBlur": 5,
    "backgroundDim": 48,
    "glassStrength": 64,
    "visualMode": "auto",
    "localFallbackHost": "",
    "localFallbackPort": 8090,
    "version": 0,
    "source": "server",
    "updated_at": 0,
}
PUBLIC_CFG = dict(DEFAULT_PUBLIC_CFG)
SHARED_DRAFTS = {
    "version": 0,
    "state_v": 3,
    "visitors": [],
    "worship": [],
    "worship_items": [],
    "harpa_items": [],
    "published_visitors": [],
    "visitor_read_index": 0,
    "published_worship": [],
    "source": "server",
    "updated_at": 0,
}
SHARED_PRESETS = {
    "version": 0,
    "alertPresets": [clean(x, 120) for x in ALERT_PRESETS if clean(x, 120)],
    "messagePresets": [clean(x, 180) for x in MESSAGE_PRESETS if clean(x, 180)],
    "source": "server",
    "updated_at": 0,
}

def re_full_hex(v):
    if not isinstance(v, str) or len(v) != 64:
        return False
    return all(ch in "0123456789abcdefABCDEF" for ch in v)

def _num(v, lo, hi, default):
    try:
        n = int(float(v))
    except Exception:
        n = default
    return max(lo, min(hi, n))

def sanitize_public_config(value):
    value = value if isinstance(value, dict) else {}
    out = dict(DEFAULT_PUBLIC_CFG)
    name = clean(value.get("churchName", out["churchName"]), 80)
    if name:
        out["churchName"] = name
    ap = clean_names(value.get("alertPresets", out["alertPresets"]), 120, 20)
    mp = clean_names(value.get("messagePresets", out["messagePresets"]), 140, 20)
    if ap:
        out["alertPresets"] = ap
    if mp:
        out["messagePresets"] = mp
    # R18 serves the background as a binary resource, avoiding reverse-proxy 413
    # errors caused by a ~1 MB base64 data URL inside JSON.
    bg = value.get("backgroundDataUrl", "")
    if isinstance(bg, str) and len(bg) <= 1200000 and (not bg or bg.startswith("data:image/")):
        out["backgroundDataUrl"] = bg
    bgurl = clean(value.get("backgroundUrl", ""), 220)
    if bgurl.startswith("/pwa-background"):
        out["backgroundUrl"] = bgurl
    bghash = clean(value.get("backgroundHash", ""), 80)
    if re_full_hex(bghash):
        out["backgroundHash"] = bghash
    out["backgroundBlur"] = _num(value.get("backgroundBlur"), 0, 18, 5)
    out["backgroundDim"] = _num(value.get("backgroundDim"), 0, 85, 48)
    out["glassStrength"] = _num(value.get("glassStrength"), 25, 90, 64)
    mode = str(value.get("visualMode", "auto"))
    out["visualMode"] = mode if mode in ("auto", "modern", "compat") else "auto"
    # RP1-HF2: a LAN endpoint is runtime state, not shared appearance.
    # Never persist one PC's IP globally because DHCP/multi-PC makes it stale.
    out["localFallbackHost"] = ""
    out["localFallbackPort"] = 8090
    try:
        out["version"] = max(0, int(value.get("version", 0) or 0))
    except Exception:
        out["version"] = 0
    out["source"] = clean(value.get("source", "server"), 96) or "server"
    try:
        out["updated_at"] = max(0, int(value.get("updated_at", 0) or 0))
    except Exception:
        out["updated_at"] = 0
    return out

def load_public_config():
    global PUBLIC_CFG
    try:
        if PUBLIC_CFG_FILE.exists():
            PUBLIC_CFG = sanitize_public_config(json.loads(PUBLIC_CFG_FILE.read_text(encoding="utf-8")))
            # HF3A: arquivos antigos não tinham revisão. Preserve o conteúdo já
            # oficial no Samsung e torne-o a revisão inicial em vez de deixar
            # dois PCs disputarem quem publica primeiro após o boot.
            if int(PUBLIC_CFG.get("version", 0) or 0) <= 0:
                PUBLIC_CFG["version"] = 1
                PUBLIC_CFG["source"] = "server-migration"
                PUBLIC_CFG["updated_at"] = now()
                tmp = PUBLIC_CFG_FILE.with_suffix(".tmp")
                tmp.write_text(json.dumps(PUBLIC_CFG, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(str(tmp), str(PUBLIC_CFG_FILE))
    except Exception as e:
        print("Aviso config pública:", e)

def save_public_config(value):
    global PUBLIC_CFG
    PUBLIC_CFG = sanitize_public_config(value)
    tmp = PUBLIC_CFG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(PUBLIC_CFG, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(PUBLIC_CFG_FILE))

def load_background_meta():
    try:
        if BACKGROUND_META_FILE.exists():
            d = json.loads(BACKGROUND_META_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except Exception as e:
        print("Aviso fundo PWA:", e)
    return {}

def save_background(data, content_type, declared_hash=""):
    global PUBLIC_CFG
    content_type = clean(content_type, 80).lower()
    if not content_type.startswith("image/"):
        raise ValueError("content_type_invalid")
    if len(data) > 950000:
        raise ValueError("background_too_large")
    digest = hashlib.sha256(data).hexdigest()
    if declared_hash and re_full_hex(declared_hash) and not hmac.compare_digest(declared_hash.lower(), digest):
        raise ValueError("background_hash_mismatch")
    tmp = BACKGROUND_FILE.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(str(tmp), str(BACKGROUND_FILE))
    meta = {"content_type": content_type, "sha256": digest, "size": len(data), "updated_at": now()}
    mt = BACKGROUND_META_FILE.with_suffix(".tmp")
    mt.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(mt), str(BACKGROUND_META_FILE))
    PUBLIC_CFG["backgroundDataUrl"] = ""
    PUBLIC_CFG["backgroundHash"] = digest
    PUBLIC_CFG["backgroundUrl"] = "/pwa-background?v=" + digest[:16]
    return meta

def clear_background():
    global PUBLIC_CFG
    for f in (BACKGROUND_FILE, BACKGROUND_META_FILE):
        try:
            f.unlink()
        except FileNotFoundError:
            pass
    PUBLIC_CFG["backgroundDataUrl"] = ""
    PUBLIC_CFG["backgroundHash"] = ""
    PUBLIC_CFG["backgroundUrl"] = ""


def sanitize_worship_items(value):
    out = []
    if not isinstance(value, list):
        return out
    for raw in value:
        if not isinstance(raw, dict):
            continue
        name = clean(raw.get("name"), 80)
        hymn = clean(raw.get("hymn"), 160)
        artist = clean(raw.get("artist"), 160)
        if not name:
            continue
        guid = clean(raw.get("guid"), 160)
        asset_title = clean(raw.get("assetTitle"), 180)
        out.append({
            "name": name,
            "hymn": hymn,
            "artist": artist,
            "guid": guid,
            "assetTitle": asset_title,
            "found": bool(raw.get("found") or guid),
            "setlistOk": bool(raw.get("setlistOk")),
        })
        if len(out) >= 30:
            break
    return out



# HF3T-RC1: chat interno e vinculos de playback independentes da Setlist.
# Nao envia avisos ao retorno nem executa links automaticamente.
def team_load():
    global TEAM_CHAT
    try:
        if TEAM_CHAT_FILE.exists():
            d = json.loads(TEAM_CHAT_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("messages"), list):
                TEAM_CHAT = {
                    "revision": max(0, int(d.get("revision", 0))),
                    "messages": d["messages"][-250:],
                    "playbacks": d.get("playbacks", {}) if isinstance(d.get("playbacks"), dict) else {},
                }
    except Exception as exc:
        print("Aviso: chat interno nao carregado:", type(exc).__name__)


def team_save():
    tmp = TEAM_CHAT_FILE.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fd:
        json.dump(TEAM_CHAT, fd, ensure_ascii=False, separators=(",", ":"))
    os.replace(str(tmp), str(TEAM_CHAT_FILE))


# Arquivos do chat: persistencia isolada, armazenamento por SHA-256.
def team_files_load():
    global TEAM_FILES
    try:
        if TEAM_FILES_PATH.exists():
            value = json.loads(TEAM_FILES_PATH.read_text(encoding="utf-8"))
            if isinstance(value, dict) and isinstance(value.get("entries"), dict):
                TEAM_FILES = {"entries": value["entries"]}
    except Exception as exc:
        print("Aviso: indice de anexos nao carregado:", type(exc).__name__)
    TEAM_FILES_DIR.mkdir(parents=True, exist_ok=True)
    TEAM_FILE_PART_DIR.mkdir(parents=True, exist_ok=True)


def team_files_save():
    path = TEAM_FILES_PATH.with_suffix(".tmp")
    with path.open("w", encoding="utf-8") as fd:
        json.dump(TEAM_FILES, fd, ensure_ascii=False, separators=(",", ":"))
    os.replace(str(path), str(TEAM_FILES_PATH))


def team_file_name(text):
    # Apenas nome para exibicao; nunca usar este valor em caminhos reais.
    name = str(text or "arquivo").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ord(ch) >= 32 and ch not in '"<>|:*?')
    return (name.strip(" .") or "arquivo")[:120]


def team_file_mime(text):
    value = str(text or "application/octet-stream").split(";", 1)[0].strip().lower()
    return value[:95] if re.fullmatch(r"[a-z0-9!#$&^_.+\-]+/[a-z0-9!#$&^_.+\-]+", value) else "application/octet-stream"


def team_file_hash(text):
    value = str(text or "").lower()
    return value if re.fullmatch(r"[a-f0-9]{64}", value) else ""


def team_file_blob(sha):
    return TEAM_FILES_DIR / sha  # apenas SHA validado


def team_files_gc():
    now_ts = int(time.time())
    for sha, info in list(TEAM_FILES["entries"].items()):
        if not team_file_hash(sha) or not isinstance(info, dict):
            continue
        if info.get("stored_on_samsung") and now_ts >= int(info.get("expires_at") or 0):
            try:
                team_file_blob(sha).unlink()
            except FileNotFoundError:
                pass
            except OSError:
                continue
            info["stored_on_samsung"] = False
    # Partes incompletas caducam apos 1h para evitar lotar o aparelho.
    try:
        for folder in TEAM_FILE_PART_DIR.iterdir():
            if folder.is_dir() and now_ts - int(folder.stat().st_mtime) > TEAM_FILE_PART_TTL:
                shutil.rmtree(str(folder), ignore_errors=True)
    except OSError:
        pass
    try:
        team_files_save()
    except Exception:
        pass


def team_file_disk_used():
    total = 0
    for file in TEAM_FILES_DIR.iterdir():
        if file.is_file() and team_file_hash(file.name):
            total += file.stat().st_size
    try:
        for folder in TEAM_FILE_PART_DIR.iterdir():
            if folder.is_dir():
                for part in folder.iterdir():
                    if part.is_file(): total += part.stat().st_size
    except OSError:
        pass
    return total


def team_file_announce(sha, name, mime, size, source, stored=False, sender_name=""):
    if not team_file_hash(sha):
        return None, "invalid_sha"
    if not isinstance(size, int) or size < 1 or size > 9007199254740991:
        return None, "invalid_size"
    # O tamanho já foi validado ANTES do upload. Não recalcular a capacidade
    # após escrever o arquivo, pois a área livre mudou durante a transferência.
    old = TEAM_FILES["entries"].get(sha)
    info = dict(old) if isinstance(old, dict) else {}
    info.update({"sha256": sha, "name": team_file_name(name), "mime": team_file_mime(mime),
                 "size": size, "created_at": int(info.get("created_at") or time.time()),
                 "stored_on_pc": bool(info.get("stored_on_pc")) or source == "pc",
                 "stored_on_samsung": bool(stored) or bool(info.get("stored_on_samsung")),
                 "expires_at": int(time.time()) + TEAM_FILE_TTL if stored else int(info.get("expires_at") or 0)})
    previous = TEAM_FILES["entries"].get(sha)
    TEAM_FILES["entries"][sha] = info
    try:
        team_files_save()
    except Exception:
        if previous is None: TEAM_FILES["entries"].pop(sha, None)
        else: TEAM_FILES["entries"][sha] = previous
        return None, "file_index_save_failed"
    match = next((m for m in TEAM_CHAT["messages"] if m.get("kind") == "file" and
                  m.get("file", {}).get("sha256") == sha), None)
    if match:
        return match, ""  # upload do mesmo conteudo por outra rota: sem duplicar mensagem
    message = {"id": secrets.token_hex(10), "created_at": now(),
               "sender": "Operador" if source == "pc" else "Recepcao",
               "sender_name": clean(sender_name, 40) if source != "pc" else "",
               "edited_at": 0, "edit_rev": 0, "kind": "file", "body": "", "url": "",
               "target_ref": "", "target": None,
               "file": {"sha256": sha, "name": info["name"], "mime": info["mime"], "size": size}}
    previous_chat = team_rollback_copy()
    TEAM_CHAT["messages"] = (TEAM_CHAT["messages"] + [message])[-250:]
    TEAM_CHAT["revision"] += 1
    if not team_commit(previous_chat):
        return None, "chat_save_failed"
    return message, ""


def team_file_rate_ok(client):
    ts = time.time()
    recent = [t for t in FILE_RATE.get(client, []) if ts - t < 3600]
    if len(recent) >= 24:
        FILE_RATE[client] = recent
        return False
    FILE_RATE[client] = recent + [ts]
    return True


def team_file_send(handler, sha):
    with LOCK:
        data = TEAM_FILES["entries"].get(sha)
        path = team_file_blob(sha)
        if data and data.get("stored_on_samsung") and int(data.get("expires_at") or 0) <= int(time.time()):
            data = None
        if not data or not data.get("stored_on_samsung") or not path.is_file():
            handler.jout({"ok": False, "error": "pc_only_or_expired"}, 410)
            return
        size = path.stat().st_size
        name = str(data.get("name") or "arquivo")
    handler.send_response(200)
    handler.send_header("Content-Type", "application/octet-stream")
    handler.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name, safe=""))
    handler.common()
    handler.send_header("Content-Length", str(size))
    handler.end_headers()
    try:
        with path.open("rb") as fh:
            shutil.copyfileobj(fh, handler.wfile, TEAM_FILE_CHUNK)
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass


def team_file_chunk(handler):
    """Uploads pequenos em partes <=512 KiB para nao exigir Nginx client_max_body_size."""
    try:
        upload_id = str(handler.headers.get("X-Stage-Upload-ID", "")).lower()
        index = int(handler.headers.get("X-Stage-Chunk-Index", "-1"))
        total = int(handler.headers.get("X-Stage-Chunk-Count", "0"))
        size = int(handler.headers.get("X-Stage-File-Size", "0"))
        length = int(handler.headers.get("Content-Length", "0"))
    except (TypeError, ValueError):
        handler.jout({"ok": False, "error": "invalid_chunk_headers"}, 400); return
    limits = team_file_capacity()
    if not re.fullmatch(r"[a-f0-9-]{20,64}", upload_id) or not (1 <= total <= (size + TEAM_FILE_UPLOAD_CHUNK_MAX - 1) // TEAM_FILE_UPLOAD_CHUNK_MAX) \
            or not (0 <= index < total) or not (1 <= size) \
            or (index == 0 and size > limits["max"]) \
            or not (1 <= length <= TEAM_FILE_UPLOAD_CHUNK_MAX) \
            or size > total * TEAM_FILE_UPLOAD_CHUNK_MAX \
            or size <= (total - 1) * TEAM_FILE_UPLOAD_CHUNK_MAX:
        handler.jout({"ok": False, "error": "invalid_chunk_bounds"}, 400); return
    auth = handler.pwa()
    if not auth:
        handler.jout({"ok": False, "error": "unauthorized"}, 401); return
    owner = hashlib.sha256(auth.encode("utf-8")).hexdigest()[:24]
    name = team_file_name(unquote(handler.headers.get("X-Stage-File-Name", "arquivo")))
    mime = team_file_mime(handler.headers.get("X-Stage-File-Type"))
    path = TEAM_FILE_PART_DIR / upload_id
    header = {"owner": owner, "name": name, "mime": mime, "size": size, "total": total}
    with TEAM_FILE_LOCK:
        if index == 0 and not path.exists():
            with LOCK:
                team_files_gc()
            if not team_file_rate_ok(handler.client_address[0]):
                handler.jout({"ok": False, "error": "upload_rate_limit"}, 429);return
        # Reserva espaco tambem para montagem temporaria do arquivo completo.
        if ((not limits["adaptive"] and team_file_disk_used() + length + size > limits["quota"])
                or (limits["adaptive"] and length + size >
                    max(0, shutil.disk_usage(str(TEAM_FILES_HOME)).free - limits["reserve"]) // 2)):
            handler.jout({"ok": False, "error": "samsung_storage_limit"}, 507);return
        if shutil.disk_usage(str(TEAM_FILES_HOME)).free < length + size + limits["reserve"]:
            handler.jout({"ok": False, "error": "samsung_free_space_reserve"}, 507);return
        if index != 0 and not path.exists():
            handler.jout({"ok": False, "error": "first_chunk_required"}, 409);return
        path.mkdir(parents=True, exist_ok=True)
        meta_path = path / "meta.json"
        if meta_path.exists():
            try:
                existing = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                handler.jout({"ok": False, "error": "chunk_metadata_broken"}, 409);return
            if existing != header:
                handler.jout({"ok": False, "error": "chunk_metadata_conflict"}, 409);return
        else:
            meta_path.write_text(json.dumps(header), encoding="utf-8")
        partial = path / (".tmp-%d" % index)
        final = path / ("%02d" % index)
        try:
            with partial.open("wb") as fd:
                remaining = length
                while remaining:
                    data = handler.rfile.read(min(remaining, TEAM_FILE_CHUNK))
                    if not data: raise IOError("incomplete_chunk")
                    fd.write(data);remaining -= len(data)
            os.replace(str(partial), str(final))
            os.utime(str(path), None)
            # O cliente envia em ordem: evita O(n²) de verificação de todos
            # os fragmentos a cada novo bloco quando os arquivos são grandes.
            if index != total - 1:
                handler.jout({"ok": True, "pending_chunks": True, "received": index + 1, "total": total})
                return
            parts = [path / ("%02d" % i) for i in range(total)]
            if any(not item.is_file() for item in parts):
                handler.jout({"ok": True, "pending_chunks": True, "received": index + 1, "total": total})
                return
            assemble = TEAM_FILES_DIR / (".assemble-" + secrets.token_hex(8))
            sha256 = hashlib.sha256();received = 0
            with assemble.open("wb") as out:
                for part in parts:
                    with part.open("rb") as fd:
                        while True:
                            data = fd.read(TEAM_FILE_CHUNK)
                            if not data: break
                            received += len(data)
                            if received > size: raise IOError("wrong_assembly_size")
                            sha256.update(data);out.write(data)
            if received != size: raise IOError("wrong_assembly_size")
            sha = sha256.hexdigest()
            blob = team_file_blob(sha)
            if not blob.exists(): os.replace(str(assemble), str(blob))
            else: assemble.unlink()
            with LOCK:
                msg, error = team_file_announce(sha, name, mime, size, "samsung", stored=True, sender_name=unquote(handler.headers.get("X-Stage-Sender-Name", "")))
            if error:
                handler.jout({"ok": False, "error": error}, 500);return
            shutil.rmtree(str(path), ignore_errors=True)
            handler.jout({"ok": True, "pending_chunks": False, "file": msg["file"], "message": msg,
                          "revision": TEAM_CHAT["revision"]})
        except (BrokenPipeError, ConnectionResetError):
            pass  # Cliente cancelou ao enviar; estado do arquivo continua consistente.
        except Exception as exc:
            try: handler.jout({"ok": False, "error": "chunk_write_failed", "detail": type(exc).__name__}, 500)
            except (BrokenPipeError, ConnectionResetError): pass
        finally:
            try: partial.unlink()
            except OSError: pass


def team_files_cleanup_loop():
    while True:
        try:
            with TEAM_FILE_LOCK:
                with LOCK: team_files_gc()
        except Exception:
            pass
        time.sleep(600)


def team_file_upload(handler):
    length = int(handler.headers.get("Content-Length") or "0")
    limits = team_file_capacity()
    if length < 1 or length > limits["max"]:
        handler.jout({"ok": False, "error": "remote_capacity_exceeded"}, 413)
        return
    name = team_file_name(unquote(handler.headers.get("X-Stage-File-Name", "arquivo")))
    mime = team_file_mime(handler.headers.get("X-Stage-File-Type"))
    remote_id = handler.client_address[0]
    with TEAM_FILE_LOCK:
        with LOCK:
            team_files_gc()
        if ((not limits["adaptive"] and team_file_disk_used() + length > limits["quota"])
                or (limits["adaptive"] and length >
                    max(0, shutil.disk_usage(str(TEAM_FILES_HOME)).free - limits["reserve"]) // 2)):
            handler.jout({"ok": False, "error": "samsung_storage_limit"}, 507)
            return
        if shutil.disk_usage(str(TEAM_FILES_HOME)).free < length + limits["reserve"]:
            handler.jout({"ok": False, "error": "samsung_free_space_reserve"}, 507)
            return
        if not team_file_rate_ok(remote_id):
            handler.jout({"ok": False, "error": "upload_rate_limit"}, 429)
            return
        TEAM_FILES_DIR.mkdir(parents=True, exist_ok=True)
        tmp = TEAM_FILES_DIR / (".part-" + secrets.token_hex(8))
        digest = hashlib.sha256()
        remaining = length
        try:
            with tmp.open("wb") as fd:
                while remaining:
                    chunk = handler.rfile.read(min(TEAM_FILE_CHUNK, remaining))
                    if not chunk: raise IOError("upload_incomplete")
                    fd.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
            sha = digest.hexdigest()
            blob = team_file_blob(sha)
            if blob.exists():
                tmp.unlink()
            else:
                os.replace(str(tmp), str(blob))
            with LOCK:
                message, err = team_file_announce(sha, name, mime, length, "samsung", stored=True, sender_name=unquote(handler.headers.get("X-Stage-Sender-Name", "")))
            if err:
                handler.jout({"ok": False, "error": err}, 500)
                return
            handler.jout({"ok": True, "file": message["file"], "message": message, "revision": TEAM_CHAT["revision"]})
        except Exception as exc:
            handler.jout({"ok": False, "error": "upload_failed", "detail": type(exc).__name__}, 500)
        finally:
            try: tmp.unlink()
            except OSError: pass


def team_norm(value):
    return " ".join(str(value or "").strip().casefold().split())


def team_ref(name, hymn, artist):
    source = "|".join((team_norm(name), team_norm(hymn), team_norm(artist)))
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:24]


def team_songs():
    # Usa os rascunhos compartilhados, mas NAO altera seus itens.
    # Se houver registros identicos, o vinculo fica bloqueado por ambiguidade.
    entries = SHARED_DRAFTS.get("worship_items", [])
    found = []
    counts = {}
    for item in entries:
        if not isinstance(item, dict):
            continue
        name, hymn, artist = (clean(item.get("name"), 80),
                              clean(item.get("hymn"), 160),
                              clean(item.get("artist"), 160))
        if not name or not hymn:
            continue
        ref = team_ref(name, hymn, artist)
        counts[ref] = counts.get(ref, 0) + 1
        found.append({"ref": ref, "name": name, "hymn": hymn, "artist": artist})
    for item in found:
        item["ambiguous"] = counts[item["ref"]] != 1
    return found


# HF5-RC3: detect HTTPS links without making a worship association mandatory.
# Keep historical chat data unchanged; cards may be derived for display only.
_TEAM_HTTPS_RE = re.compile(r"https://[^\s<>\"'`]+", re.IGNORECASE)
_TEAM_YT_HOSTS = frozenset(("youtube.com", "www.youtube.com", "m.youtube.com",
                            "music.youtube.com", "youtu.be", "www.youtube-nocookie.com",
                            "youtube-nocookie.com"))


def team_valid_youtube(url):
    from urllib.parse import urlsplit, parse_qs
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower().rstrip(".")
        if u.scheme.lower() != "https" or host not in _TEAM_YT_HOSTS or u.username or u.password or u.port:
            return False
        chunks = u.path.split("/")
        if host == "youtu.be":
            video = chunks[1] if len(chunks) > 1 else ""
        elif len(chunks) > 2 and chunks[1] in ("shorts", "live", "embed"):
            video = chunks[2]
        else:
            video = (parse_qs(u.query).get("v") or [""])[0]
        return bool(re.fullmatch(r"[A-Za-z0-9_-]{11}", video))
    except (ValueError, TypeError):
        return False


def team_extract_link(text):
    """Extract one HTTPS URL, preferring a valid YouTube video among multiple links."""
    options = []
    for match in _TEAM_HTTPS_RE.finditer(str(text or "")):
        value = match.group(0).rstrip(".,;:!?)]}")
        try:
            from urllib.parse import urlsplit
            u = urlsplit(value)
            if u.scheme.lower() != "https" or not u.hostname or u.username or u.password or u.port:
                continue
            options.append((value, team_valid_youtube(value)))
        except (ValueError, TypeError):
            continue
    return next(((url, is_yt) for url, is_yt in options if is_yt),
                options[0] if options else ("", False))


def team_remove_link_from_body(body, url):
    """Avoid repeating the same URL above a card; preserve any accompanying note."""
    if not url:
        return body
    return clean(str(body or "").replace(url, "", 1), 700)


def team_owner_hash(raw):
    raw = str(raw or '')
    if not re.fullmatch(r'[a-f0-9]{64}', raw):
        return ''
    return hmac.new(AUTH_KEY, ('chat-owner:' + raw).encode('ascii'), hashlib.sha256).hexdigest()

def team_snapshot(owner_hash=''):
    songs = team_songs()
    playbacks = TEAM_CHAT.get("playbacks", {})
    displayed = []
    for row in TEAM_CHAT["messages"][-100:]:
        # Legacy messages: a pasted URL was saved as plain text. Convert only
        # the HTTP response, not the JSON on disk, to avoid historical changes.
        if row.get("kind") == "text" and not row.get("url"):
            historic_url, is_youtube = team_extract_link(row.get("body"))
            if historic_url:
                row = dict(row)
                row["kind"] = "playback" if is_youtube else "link"
                row["url"] = historic_url
                row["body"] = team_remove_link_from_body(row.get("body"), historic_url)
        if row.get("kind") == "file" and isinstance(row.get("file"), dict):
            row = dict(row)
            f = dict(row["file"])
            current = TEAM_FILES["entries"].get(str(f.get("sha256") or ""), {})
            f["available_remote"] = bool(current.get("stored_on_samsung") and
                                         int(current.get("expires_at") or 0) > int(time.time()))
            f["available_pc"] = bool(current.get("stored_on_pc"))
            f["expires_at"] = int(current.get("expires_at") or 0)
            row["file"] = f
        # Nunca divulgar hashes de autoria a outras PWAs. Direitos calculados
        # no servidor usando o segredo deste navegador (HF10).
        can_own = bool(owner_hash and row.get('sender') == 'Recepcao' and
                       hmac.compare_digest(str(row.get('owner_hash') or ''), owner_hash))
        row = dict(row)
        row.pop('owner_hash', None)
        if can_own:
            row['can_delete'] = True
            if row.get('kind') != 'file':
                row['can_edit'] = True
        displayed.append(row)
    return {"ok": True, "revision": TEAM_CHAT["revision"],
            "messages": displayed,
            "songs": songs, "playbacks": playbacks,
            "media_uploads_enabled": True,
            "file_remote_max_bytes": team_file_capacity()["max"],
            "file_remote_limits_adaptive": team_file_capacity()["adaptive"],
            "file_remote_ttl_hours": TEAM_FILE_TTL // 3600}


def team_prepare(d, exclude_id=""):
    """Validacao comum para criar/editar sem efeitos colaterais."""
    if not isinstance(d, dict):
        return None, "invalid_payload"
    kind = clean(d.get("kind"), 20).lower()
    if kind not in ("text", "link", "playback"):
        return None, "invalid_kind"
    body = clean(d.get("body"), 700)
    url = clean(d.get("url"), 1000)
    target_ref = clean(d.get("target_ref"), 32).lower()
    if kind == "text":
        if not body:
            return None, "empty_message"
        detected, is_youtube = team_extract_link(body)
        if detected:
            kind = "playback" if is_youtube else "link"
            url = detected
            body = team_remove_link_from_body(body, detected)
    elif kind in ("link", "playback"):
        # Some older clients submit the link inside the text field.
        if not url:
            detected, _ = team_extract_link(body)
            if detected:
                url = detected
                body = team_remove_link_from_body(body, detected)
        if team_valid_youtube(url):
            kind = "playback"
    if kind in ("link", "playback"):
        from urllib.parse import urlsplit
        try:
            u = urlsplit(url)
            host = (u.hostname or "").casefold().rstrip(".")
            if u.scheme != "https" or not host or u.username or u.password or u.port:
                return None, "invalid_https_url"
            if len(url) > 1000 or any(ord(c) < 32 for c in url):
                return None, "invalid_https_url"
            if kind == "playback" and host not in (
                    "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
                    "www.youtube-nocookie.com", "youtube-nocookie.com", "music.youtube.com"):
                return None, "youtube_url_required"
        except Exception:
            return None, "invalid_https_url"
    target = None
    if kind == "playback" and target_ref:
        matches = [x for x in team_songs() if x["ref"] == target_ref]
        if len(matches) != 1 or matches[0]["ambiguous"]:
            return None, "song_not_unique_or_missing"
        target = {k: matches[0][k] for k in ("ref", "name", "hymn", "artist")}
        if any(x.get("url") == url and x.get("id") != exclude_id
               for x in TEAM_CHAT.get("playbacks", {}).get(target_ref, [])):
            return None, "playback_already_linked"
    return {"kind": kind, "body": body, "url": url if kind != "text" else "",
            "target_ref": target_ref if target else "", "target": target}, ""


def team_rollback_copy():
    # Estado inteiramente JSON: copia profunda para transacao de escrita.
    return json.loads(json.dumps(TEAM_CHAT, ensure_ascii=False))


def team_commit(previous):
    try:
        team_save()
    except Exception:
        TEAM_CHAT.clear()
        TEAM_CHAT.update(previous)
        return False
    return True


def team_add(d, sender, owner_hash=''):
    prepared, error = team_prepare(d)
    if error:
        return None, error
    item = {"id": secrets.token_hex(10), "created_at": now(), "sender": sender,
            "sender_name": clean(d.get("sender_name"), 40) if sender == "Recepcao" else "",
            "edited_at": 0, "edit_rev": 0, **prepared}
    if sender == 'Recepcao' and owner_hash:
        item['owner_hash'] = owner_hash
    previous = team_rollback_copy()
    TEAM_CHAT["revision"] += 1
    TEAM_CHAT["messages"] = (TEAM_CHAT["messages"] + [item])[-250:]
    if item["kind"] == "playback" and item.get("target_ref"):
        TEAM_CHAT.setdefault("playbacks", {}).setdefault(item["target_ref"], []).append(
            {"url": item["url"], "id": item["id"], "created_at": item["created_at"], "sender": sender})
    if not team_commit(previous):
        return None, "save_failed"
    return item, ""


def team_edit(d, is_operator=False, owner_hash=''):
    if not isinstance(d, dict):
        return None, "invalid_payload"
    message_id = clean(d.get("id"), 32)
    current = next((m for m in TEAM_CHAT["messages"] if m.get("id") == message_id), None)
    if not current:
        return None, "message_not_found"
    # HF10: compartilhar o nome Recepcao nao concede edicao de mensagens
    # enviadas por outro navegador. A mesma prova criptografica usada pelo X
    # deve ser obrigatoria para alterar corpo, link e vinculo de mensagens proprias.
    if not is_operator:
        expected_owner = str(current.get('owner_hash') or '')
        if not owner_hash or not expected_owner or not hmac.compare_digest(expected_owner, owner_hash):
            return None, 'not_message_owner'
    try:
        expected = int(d.get("expected_edit_rev", -1))
    except (TypeError, ValueError):
        expected = -1
    if expected != int(current.get("edit_rev", 0)):
        return None, "edit_conflict"
    prepared, error = team_prepare(d, exclude_id=message_id)
    if error:
        return None, error
    previous = team_rollback_copy()
    if current.get("kind") == "playback" and current.get("target_ref"):
        old_ref = current.get("target_ref", "")
        old_records = TEAM_CHAT.get("playbacks", {}).get(old_ref, [])
        TEAM_CHAT["playbacks"][old_ref] = [v for v in old_records if v.get("id") != message_id]
        if not TEAM_CHAT["playbacks"][old_ref]:
            del TEAM_CHAT["playbacks"][old_ref]
    current.update(prepared)
    if not is_operator and clean(d.get("sender_name"), 40):
        current["sender_name"] = clean(d.get("sender_name"), 40)
    current["edited_at"] = now()
    current["edit_rev"] = int(current.get("edit_rev", 0)) + 1
    if current["kind"] == "playback" and current.get("target_ref"):
        TEAM_CHAT.setdefault("playbacks", {}).setdefault(current["target_ref"], []).append(
            {"url": current["url"], "id": message_id, "created_at": current["created_at"],
             "sender": current["sender"]})
    TEAM_CHAT["revision"] += 1
    if not team_commit(previous):
        return None, "save_failed"
    return current, ""



def team_relink(d):
    """HF12-HF2: PWA association only; never grant edit rights over operator messages.

    Source URL, author and body are immutable for ordinary PWA clients. For
    legacy text messages containing YouTube URL, normalize into playback.
    Preserve optimistic revision and the single-link-per-song rule.
    """
    if not isinstance(d, dict):
        return None, "invalid_payload"
    message_id = clean(d.get("id"), 32)
    current = next((m for m in TEAM_CHAT["messages"] if m.get("id") == message_id), None)
    if not current:
        return None, "message_not_found"
    if current.get("kind") == "file":
        return None, "playback_link_required"
    try:
        expected = int(d.get("expected_edit_rev", -1))
    except (TypeError, ValueError):
        expected = -1
    if expected != int(current.get("edit_rev", 0)):
        return None, "edit_conflict"
    existing_url = clean(current.get("url"), 1000)
    existing_body = clean(current.get("body"), 700)
    if not existing_url:
        existing_url, _ = team_extract_link(existing_body)
    if not team_valid_youtube(existing_url):
        return None, "playback_link_required"
    # No other client-supplied fields reach team_prepare.
    prepared, error = team_prepare({"kind": "playback", "body": existing_body,
                                    "url": existing_url,
                                    "target_ref": clean(d.get("target_ref"), 32).lower()},
                                   exclude_id=message_id)
    if error:
        return None, error
    previous = team_rollback_copy()
    old_ref = current.get("target_ref", "")
    if old_ref:
        records = TEAM_CHAT.get("playbacks", {}).get(old_ref, [])
        TEAM_CHAT["playbacks"][old_ref] = [x for x in records if x.get("id") != message_id]
        if not TEAM_CHAT["playbacks"][old_ref]:
            del TEAM_CHAT["playbacks"][old_ref]
    # Normalize a historic text link without changing the message's author.
    current.update(prepared)
    current["edited_at"] = now()
    current["edit_rev"] = int(current.get("edit_rev", 0)) + 1
    if current.get("target_ref"):
        TEAM_CHAT.setdefault("playbacks", {}).setdefault(current["target_ref"], []).append(
            {"url": current["url"], "id": message_id,
             "created_at": current["created_at"], "sender": current["sender"]})
    TEAM_CHAT["revision"] += 1
    if not team_commit(previous):
        return None, "save_failed"
    return current, ""

def team_delete_own(d, owner_hash='', is_operator=False):
    if not isinstance(d, dict):
        return None, 'invalid_payload'
    message_id = clean(d.get('id'), 32)
    msg = next((x for x in TEAM_CHAT['messages'] if x.get('id') == message_id), None)
    if msg is None:
        return None, 'message_not_found'
    if not is_operator:
        expected = str(msg.get('owner_hash') or '')
        if not owner_hash or not expected or not hmac.compare_digest(expected, owner_hash):
            return None, 'not_message_owner'
    try:
        rev = int(d.get('expected_edit_rev', -1))
    except (TypeError, ValueError):
        rev = -1
    if rev != int(msg.get('edit_rev', 0)):
        return None, 'edit_conflict'
    previous = team_rollback_copy()
    TEAM_CHAT['messages'] = [x for x in TEAM_CHAT['messages'] if x.get('id') != message_id]
    for ref in list(TEAM_CHAT.get('playbacks', {})):
        rows = TEAM_CHAT['playbacks'].get(ref, [])
        remaining = [row for row in rows if row.get('id') != message_id]
        if remaining: TEAM_CHAT['playbacks'][ref] = remaining
        else: del TEAM_CHAT['playbacks'][ref]
    TEAM_CHAT['revision'] += 1
    if not team_commit(previous):
        return None, 'save_failed'
    return {'id': message_id, 'deleted': True}, ''

def team_clear_history(d):
    """Operador somente; preserva todos os vinculos de playbacks."""
    if not isinstance(d, dict) or d.get("confirm") != "LIMPAR_CONVERSA":
        return None, "confirmation_required"
    try:
        expected = int(d.get("expected_revision", -1))
    except (ValueError, TypeError):
        expected = -1
    if expected != TEAM_CHAT["revision"]:
        return None, "revision_conflict"
    old = team_rollback_copy()
    count = len(TEAM_CHAT["messages"])
    TEAM_CHAT["messages"] = []
    TEAM_CHAT["revision"] += 1
    if not team_commit(old):
        return None, "save_failed"
    return {"cleared": count, "playbacks_preserved": True}, ""

def sanitize_harpa_items(value):
    out = []
    if not isinstance(value, list):
        return out
    for raw in value:
        if not isinstance(raw, dict):
            continue
        number = clean(raw.get("number"), 16)
        if not number:
            continue
        status = clean(raw.get("status"), 16).lower()
        if status not in ("pending", "current", "done"):
            status = "pending"
        try:
            added_at = max(0, int(raw.get("addedAt", 0) or 0))
        except Exception:
            added_at = 0
        try:
            played_at = max(0, int(raw.get("playedAt", 0) or 0))
        except Exception:
            played_at = 0
        guid = clean(raw.get("guid"), 160)
        out.append({
            "number": number,
            "title": clean(raw.get("title"), 180),
            "hymn": clean(raw.get("hymn"), 180),
            "guid": guid,
            "status": status,
            "found": bool(raw.get("found") or guid),
            "addedAt": added_at,
            "playedAt": played_at,
        })
        if len(out) >= 60:
            break
    return out


def sanitize_shared_drafts(value):
    value = value if isinstance(value, dict) else {}
    try:
        version = max(0, int(value.get("version", 0)))
    except Exception:
        version = 0
    try:
        state_v = max(1, int(value.get("state_v", 1)))
    except Exception:
        state_v = 1
    try:
        updated_at = max(0, int(value.get("updated_at", 0)))
    except Exception:
        updated_at = 0
    source = clean(value.get("source"), 96) or "server"
    worship_items = sanitize_worship_items(value.get("worship_items", []))
    worship = clean_names(value.get("worship", []), 80, 30)
    if worship_items:
        worship = [x["name"] for x in worship_items]
    published_visitors = clean_names(value.get("published_visitors", []), 80, 40)
    try:
        read_index = int(value.get("visitor_read_index", 0))
    except Exception:
        read_index = 0
    read_index = max(0, min(len(published_visitors), read_index))
    return {
        "version": version,
        "state_v": state_v,
        "visitors": clean_names(value.get("visitors", []), 80, 40),
        "worship": worship,
        "worship_items": worship_items,
        "harpa_items": sanitize_harpa_items(value.get("harpa_items", [])),
        "published_visitors": published_visitors,
        "visitor_read_index": read_index,
        "published_worship": clean_names(value.get("published_worship", []), 80, 30),
        "source": source,
        "updated_at": updated_at,
    }

def load_shared_drafts():
    global SHARED_DRAFTS
    try:
        if DRAFTS_FILE.exists():
            SHARED_DRAFTS = sanitize_shared_drafts(json.loads(DRAFTS_FILE.read_text(encoding="utf-8")))
    except Exception as e:
        print("Aviso listas compartilhadas:", e)

def save_shared_drafts():
    tmp = DRAFTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(SHARED_DRAFTS, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(DRAFTS_FILE))

def update_shared_drafts(value, source):
    global SHARED_DRAFTS
    value = value if isinstance(value, dict) else {}
    visitors = clean_names(value.get("visitors", SHARED_DRAFTS.get("visitors", [])), 80, 40)
    worship_items = sanitize_worship_items(value.get("worship_items", SHARED_DRAFTS.get("worship_items", [])))
    worship = clean_names(value.get("worship", SHARED_DRAFTS.get("worship", [])), 80, 30)
    if worship_items:
        worship = [x["name"] for x in worship_items]
    harpa_items = sanitize_harpa_items(value.get("harpa_items", SHARED_DRAFTS.get("harpa_items", [])))
    published_visitors = clean_names(value.get("published_visitors", SHARED_DRAFTS.get("published_visitors", [])), 80, 40)
    published_worship = clean_names(value.get("published_worship", SHARED_DRAFTS.get("published_worship", [])), 80, 30)
    try:
        read_index = int(value.get("visitor_read_index", SHARED_DRAFTS.get("visitor_read_index", 0)))
    except Exception:
        read_index = 0
    read_index = max(0, min(len(published_visitors), read_index))
    try:
        state_v = int(value.get("state_v", SHARED_DRAFTS.get("state_v", 1)))
    except Exception:
        state_v = 1
    next_version = int(SHARED_DRAFTS.get("version", 0)) + 1
    SHARED_DRAFTS = {
        "version": next_version,
        "state_v": max(3, state_v),
        "visitors": visitors,
        "worship": worship,
        "worship_items": worship_items,
        "harpa_items": harpa_items,
        "published_visitors": published_visitors,
        "visitor_read_index": read_index,
        "published_worship": published_worship,
        "source": clean(source, 96) or "unknown",
        "updated_at": now(),
    }
    save_shared_drafts()
    return dict(SHARED_DRAFTS)


def sanitize_shared_presets(value):
    value = value if isinstance(value, dict) else {}
    try:
        version = max(0, int(value.get("version", 0)))
    except Exception:
        version = 0
    try:
        updated_at = max(0, int(value.get("updated_at", 0)))
    except Exception:
        updated_at = 0
    alerts = clean_names(value.get("alertPresets", []), 120, 30)
    messages = clean_names(value.get("messagePresets", []), 180, 30)
    return {
        "version": version,
        "alertPresets": alerts,
        "messagePresets": messages,
        "source": clean(value.get("source"), 96) or "server",
        "updated_at": updated_at,
    }

def load_shared_presets():
    global SHARED_PRESETS
    try:
        if PRESETS_FILE.exists():
            SHARED_PRESETS = sanitize_shared_presets(json.loads(PRESETS_FILE.read_text(encoding="utf-8")))
        else:
            # Primeira migração: usa os presets já presentes na configuração pública.
            base = {
                "version": 0,
                "alertPresets": PUBLIC_CFG.get("alertPresets", SHARED_PRESETS.get("alertPresets", [])),
                "messagePresets": PUBLIC_CFG.get("messagePresets", SHARED_PRESETS.get("messagePresets", [])),
                "source": "migration",
                "updated_at": now(),
            }
            SHARED_PRESETS = sanitize_shared_presets(base)
    except Exception as e:
        print("Aviso presets compartilhados:", e)

def save_shared_presets():
    tmp = PRESETS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(SHARED_PRESETS, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(PRESETS_FILE))

def update_shared_presets(value, source):
    global SHARED_PRESETS
    value = value if isinstance(value, dict) else {}
    alerts = clean_names(value.get("alertPresets", SHARED_PRESETS.get("alertPresets", [])), 120, 30)
    messages = clean_names(value.get("messagePresets", SHARED_PRESETS.get("messagePresets", [])), 180, 30)
    next_version = int(SHARED_PRESETS.get("version", 0)) + 1
    SHARED_PRESETS = {
        "version": next_version,
        "alertPresets": alerts,
        "messagePresets": messages,
        "source": clean(source, 96) or "unknown",
        "updated_at": now(),
    }
    save_shared_presets()
    # A PWA continua consumindo /api/pwa/config; espelha somente os arrays.
    PUBLIC_CFG["alertPresets"] = alerts
    PUBLIC_CFG["messagePresets"] = messages
    save_public_config(PUBLIC_CFG)
    return dict(SHARED_PRESETS)

PAGE = r'''<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#111827"><title>AD Madureira</title><link rel="manifest" href="/manifest-r186-hf5.webmanifest"><link rel="icon" type="image/png" sizes="192x192" href="/icon-hf5-192.png"><link rel="apple-touch-icon" href="/icon-hf5-192.png">
<style>
:root{--glass-alpha:.64}
html,body{margin:0;min-height:100%;background:#111;color:#fff;font-family:Arial,"Segoe UI",sans-serif}*{box-sizing:border-box}button,input,textarea{font:inherit}.bg{position:fixed;z-index:0;inset:-18px;background:linear-gradient(145deg,#31425c,#10151d);background-position:center;background-size:cover;transform:scale(1.05);filter:grayscale(.35) brightness(.62);-webkit-filter:grayscale(.35) brightness(.62)}.shade{position:fixed;z-index:1;inset:0;background:rgba(18,22,28,.48)}.app{position:relative;z-index:2;max-width:540px;margin:0 auto;padding:17px 14px 30px}.top{display:table;width:100%;margin-bottom:13px}.brand,.right{display:table-cell;vertical-align:middle}.brand{font-size:21px;font-weight:bold}.right{text-align:right}.clock{font-size:13px;color:#dce3ed;margin-right:8px}.led{display:inline-block;width:8px;height:8px;border-radius:50%;background:#7a7a7a;margin-right:5px}.led.ok{background:#53e59b;box-shadow:0 0 10px #53e59b}.status{font-size:11px;color:#e7edf6}.glass{background:rgba(24,30,40,var(--glass-alpha,.64));border:1px solid rgba(255,255,255,.16);border-radius:18px;box-shadow:0 10px 30px rgba(0,0,0,.18)}.card{padding:13px;margin-bottom:11px}.label{font-size:10px;letter-spacing:1.6px;font-weight:bold;color:#d7deea;margin-bottom:8px}.inputrow{display:table;width:100%}.inputcell,.buttoncell{display:table-cell;vertical-align:middle}.buttoncell{width:112px;padding-left:7px}input,textarea{width:100%;border:1px solid rgba(255,255,255,.2);background:rgba(6,10,16,.72);color:#fff;border-radius:12px;min-height:49px;padding:10px 12px;outline:none}.primary{width:100%;min-height:49px;border:1px solid rgba(141,167,255,.6);border-radius:12px;background:#4768cc;color:#fff;font-weight:bold}.visitorlist{margin-top:9px;max-height:170px;overflow:auto}.visitor{display:table;width:100%;padding:8px 4px;border-top:1px solid rgba(255,255,255,.10)}.visitorname,.visitorremove{display:table-cell;vertical-align:middle}.visitorremove{width:40px;text-align:right}.x{border:0;background:transparent;color:#ff9da5;font-size:21px}.sendlist{margin-top:10px;width:100%;min-height:47px;border-radius:12px;border:1px solid rgba(91,220,159,.45);background:rgba(29,101,67,.82);color:#fff;font-weight:bold}.opportunity{border-color:rgba(247,215,116,.30);box-shadow:0 10px 30px rgba(0,0,0,.18),inset 0 1px 0 rgba(255,255,255,.08)}.opportunity .label{color:#f7d774}.worshipbtn{width:100%;min-height:49px;border:1px solid rgba(247,215,116,.55);border-radius:12px;background:rgba(138,103,24,.72);color:#fff;font-weight:bold}.actions{font-size:0;margin:0 -4px 11px}.action{display:inline-block;width:33.333%;padding:4px;vertical-align:top}.action button{width:100%;height:95px;border-radius:18px;border:1px solid rgba(255,255,255,.18);background:rgba(25,31,42,var(--glass-alpha,.64));color:#fff;font-size:13px;font-weight:bold}.action .ico{display:block;font-size:26px;margin-bottom:8px}.footer{font-size:10px;color:#c2cad6;text-align:center;padding-top:6px}.toast{position:fixed;z-index:40;left:50%;bottom:18px;transform:translateX(-50%);width:calc(100% - 28px);max-width:510px;padding:11px 13px;border-radius:13px;background:#162019;border:1px solid #356248;color:#a9efc6;font-size:12px;display:none}.toast.err{background:#2b171b;border-color:#71353d;color:#ffbcc1}.sheetShade{display:none;position:fixed;z-index:29;inset:0;background:rgba(0,0,0,.52)}.sheet{display:none;position:fixed;z-index:30;left:50%;bottom:0;transform:translateX(-50%);width:100%;max-width:540px;max-height:82%;overflow:auto;background:rgba(18,23,31,.98);border:1px solid rgba(255,255,255,.18);border-bottom:0;border-radius:24px 24px 0 0;padding:13px 14px 22px;overscroll-behavior-y:contain}.handle{width:42px;height:4px;border-radius:99px;background:#697180;margin:0 auto 13px}.sheet h2{margin:0 0 13px;font-size:19px}.preset{width:100%;text-align:left;min-height:48px;margin-bottom:7px;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.07);color:#fff;border-radius:12px;padding:10px 12px}.preset.selected{border-color:#7ea6ff;background:rgba(75,112,195,.36)}.field{margin-bottom:9px}.field label{display:block;font-size:10px;font-weight:bold;letter-spacing:1.2px;color:#cbd4df;margin-bottom:5px}.bigsend{width:100%;min-height:51px;border-radius:13px;border:1px solid rgba(141,167,255,.6);background:#4768cc;color:#fff;font-weight:bold;margin-top:4px}.sendRow{display:grid;grid-template-columns:1fr auto;gap:8px;align-items:stretch}.strobe{min-width:58px;min-height:51px;margin-top:4px;border-radius:13px;border:1px solid rgba(255,92,103,.42);background:rgba(89,24,31,.72);color:#ffbdc2;font-size:18px;font-weight:bold}.strobe.active{background:#a8202d;border-color:#ff6572;color:#fff;box-shadow:0 0 16px rgba(255,75,90,.42)}.cancel{width:100%;min-height:44px;border:0;background:transparent;color:#bbc3cf;margin-top:5px}.shortcut{display:inline-block;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.07);color:#fff;border-radius:999px;padding:8px 10px;margin:3px;font-size:11px}.shortcut.selected{border-color:#7ea6ff;background:rgba(75,112,195,.42)}.sheetBack{display:block;width:100%;padding:5px 0 12px;border:0;background:transparent;color:#aab3c2;cursor:pointer;touch-action:none}.sheetBack .handle{display:block;margin:0 auto 7px}.backHint{font-size:10px;letter-spacing:.2px}.loginWrap{position:relative;z-index:5;max-width:540px;margin:0 auto;padding:18px 14px}.loginCard{padding:18px;margin-top:8px}.loginCard h2{margin:0 0 9px;font-size:19px}.loginCard p{font-size:12px;color:#c8d0dc}.loginCard button{margin-top:8px}.loginMsg{min-height:18px;font-size:11px;color:#ffafb5}.topLogout{display:none;border:0;background:transparent;color:#aeb8c7;font-size:11px;padding:4px 0 4px 10px}.connStack{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;min-height:25px;margin:-4px 0 7px;text-align:center}.connLine{display:flex;align-items:center;justify-content:center;gap:5px;min-height:11px}.connStack .status{font-size:9px;line-height:1.05;font-weight:800;letter-spacing:.45px;text-transform:uppercase;color:#cbd5e1}.connStack .led{width:6px;height:6px;flex:0 0 6px}.connStack .led.ok{box-shadow:0 0 8px rgba(86,214,138,.5)}@supports ((backdrop-filter:blur(10px)) or (-webkit-backdrop-filter:blur(10px))){.glass,.action button,.sheet{background:rgba(28,35,47,var(--glass-alpha,.64));backdrop-filter:blur(18px) saturate(135%);-webkit-backdrop-filter:blur(18px) saturate(135%);box-shadow:inset 0 1px 0 rgba(255,255,255,.18),0 14px 38px rgba(0,0,0,.22)}}@media(max-width:350px){.action button{height:83px;font-size:11px}.buttoncell{width:96px}.brand{font-size:18px}}

/* ===== 0.6B RESPONSIVE PATCH ===== */
html{-webkit-text-size-adjust:100%;text-size-adjust:100%;width:100%;overflow-x:hidden}
body{width:100%;overflow-x:hidden}
.app{width:100%;max-width:860px;padding:18px clamp(12px,3vw,24px) calc(28px + env(safe-area-inset-bottom));}
.loginWrap{width:100%;max-width:620px;padding:18px clamp(12px,3vw,24px)}
.top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.brand,.right{display:block}.brand{font-size:clamp(21px,4vw,30px);line-height:1.1}.right{margin-left:auto;white-space:nowrap}
.card{padding:clamp(14px,2.6vw,20px);margin-bottom:14px}
.label{font-size:clamp(10px,1.8vw,12px)}
.inputrow{display:grid;grid-template-columns:minmax(0,1fr) 150px;gap:10px;align-items:stretch}
.inputcell,.buttoncell{display:block;width:auto;padding:0}
input,textarea{min-width:0;font-size:16px;min-height:54px}
.primary,.worshipbtn,.sendlist{min-height:54px;font-size:clamp(14px,2.2vw,17px)}
.actions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:0 0 13px;font-size:initial}
.action{display:block;width:auto;padding:0}.action button{height:auto;min-height:104px;padding:14px 8px;font-size:clamp(12px,2vw,15px)}
.action .ico{font-size:clamp(24px,5vw,32px)}
.footer{font-size:11px;padding-bottom:env(safe-area-inset-bottom)}
.sheet{width:min(100%,860px);max-width:860px;max-height:90dvh;padding:14px clamp(14px,3vw,22px) calc(22px + env(safe-area-inset-bottom))}
.sheet h2{font-size:clamp(20px,4vw,26px)}
.preset{font-size:15px;min-height:52px}.shortcut{font-size:13px;padding:9px 12px}.bigsend,.strobe{min-height:54px}
.toast{max-width:820px}

@media(max-width:1100px){
  .app{max-width:none;width:100%;}
  .loginWrap{max-width:none;width:100%;}
  .sheet{max-width:none;width:100%;}
}
@media(max-width:620px){
  .app{padding:12px 10px calc(24px + env(safe-area-inset-bottom));}
  .loginWrap{padding:12px 10px}
  .top{margin-bottom:12px}
  .right{width:100%;display:flex;align-items:center;justify-content:flex-start;gap:6px;margin-left:0;flex-wrap:wrap}
  .clock{font-size:12px;margin-right:2px}.status,.topLogout{font-size:11px}
  .inputrow{grid-template-columns:1fr}
  .buttoncell{width:100%}
  .primary,.worshipbtn{width:100%}
  .card{border-radius:16px;padding:14px}
  .actions{gap:8px}
  .action button{min-height:88px;border-radius:16px;font-size:12px;padding:10px 4px}
  .action .ico{font-size:24px;margin-bottom:6px}
  .visitorlist{max-height:220px}
  .sheet{left:50%;transform:translateX(-50%);width:100vw;max-width:none;border-radius:22px 22px 0 0;padding:12px 12px calc(18px + env(safe-area-inset-bottom));}
  .sheetBack{padding-top:2px}.sendRow{grid-template-columns:minmax(0,1fr) 58px}
}
@media(max-width:380px){
  .app{padding-left:8px;padding-right:8px}
  .brand{font-size:20px}
  .action button{min-height:82px;font-size:11px}
  .action .ico{font-size:22px}
}



/* ===== 0.6B MOBILE SCALE R2 — visual próximo ao 08G local ===== */
@media(max-width:900px){
  .app{width:100%;max-width:620px;margin:0 auto;padding:22px 18px calc(34px + env(safe-area-inset-bottom));}
  .top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:nowrap;margin-bottom:18px}
  .brand{font-size:32px;line-height:1.05;font-weight:800;white-space:nowrap}
  .right{width:auto;display:flex;align-items:center;justify-content:flex-end;gap:7px;margin-left:auto;white-space:nowrap;flex-wrap:nowrap}
  .clock{font-size:16px;margin-right:2px}.status,.topLogout{font-size:13px}.led{width:10px;height:10px;margin-right:2px}
  .card{padding:22px;border-radius:22px;margin-bottom:18px}
  .label{font-size:13px;letter-spacing:2px;margin-bottom:12px}
  .inputrow{display:grid;grid-template-columns:minmax(0,1fr) 168px;gap:12px;align-items:stretch}
  .inputcell,.buttoncell{display:block;width:auto;padding:0}
  input,textarea{min-width:0;min-height:66px;border-radius:15px;padding:14px 16px;font-size:20px}
  .primary,.worshipbtn{width:100%;min-height:66px;border-radius:15px;font-size:18px}
  .visitorlist{margin-top:12px;max-height:260px}.visitor{padding:12px 7px;font-size:20px}.x{font-size:28px}
  .sendlist{min-height:64px;margin-top:14px;border-radius:15px;font-size:18px}
  .opportunity .hint{font-size:12px}
  .actions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:2px 0 18px;font-size:initial}
  .action{display:block;width:auto;padding:0}.action button{min-height:130px;height:auto;border-radius:22px;padding:16px 8px;font-size:18px}
  .action .ico{font-size:38px;margin-bottom:12px}.footer{font-size:13px;padding-top:4px}
  .sheet{width:min(100%,620px);max-width:620px;max-height:92dvh;padding:17px 18px calc(26px + env(safe-area-inset-bottom));border-radius:26px 26px 0 0}
  .sheet h2{font-size:27px}.field label{font-size:12px}.preset{font-size:17px;min-height:58px}.shortcut{font-size:15px;padding:10px 13px}.bigsend,.strobe{min-height:60px;font-size:16px}.cancel{font-size:15px}
  .toast{max-width:590px;font-size:14px;padding:13px 15px}
}
@media(max-width:520px){
  .app{max-width:none;padding:16px 12px calc(28px + env(safe-area-inset-bottom));}
  .brand{font-size:27px}.clock{font-size:14px}.status,.topLogout{font-size:12px}
  .card{padding:18px;border-radius:20px;margin-bottom:15px}.label{font-size:12px;letter-spacing:1.7px;margin-bottom:10px}
  .inputrow{grid-template-columns:minmax(0,1fr) 138px;gap:9px}
  input,textarea{min-height:59px;border-radius:14px;padding:12px 14px;font-size:17px}
  .primary,.worshipbtn{min-height:59px;border-radius:14px;font-size:16px}
  .visitor{padding:10px 6px;font-size:18px}.x{font-size:25px}.sendlist{min-height:58px;font-size:16px}
  .actions{gap:9px;margin-bottom:15px}.action button{min-height:112px;border-radius:19px;padding:13px 5px;font-size:15px}.action .ico{font-size:32px;margin-bottom:9px}
  .footer{font-size:11px}.sheet{width:100vw;max-width:none;padding:14px 13px calc(20px + env(safe-area-inset-bottom))}.sheet h2{font-size:23px}
}
@media(max-width:370px){
  .app{padding-left:9px;padding-right:9px}.brand{font-size:24px}
  .inputrow{grid-template-columns:minmax(0,1fr) 122px;gap:7px}
  input,textarea{font-size:16px;padding-left:11px;padding-right:11px}.primary,.worshipbtn{font-size:14px}
  .action button{min-height:102px;font-size:13px}.action .ico{font-size:28px}
}


/* ===== R18.4 PWA: CABEÇALHO EQUILIBRADO + VISITANTES EXPANSÍVEL ===== */
.top{display:flex!important;align-items:flex-start!important;justify-content:space-between!important;gap:8px!important;flex-wrap:nowrap!important;margin-bottom:7px!important}
.brand{font-size:30px!important;line-height:1.02!important;white-space:nowrap!important;font-weight:850!important;align-self:center!important}
.right{display:flex!important;flex-direction:column!important;align-items:flex-end!important;justify-content:flex-start!important;gap:1px!important;width:auto!important;margin:0!important;white-space:nowrap!important}
.clock{font-size:14px!important;line-height:1.05!important;margin:0 0 2px!important;color:#f3f6fa!important;font-weight:850!important}
.connStack{display:flex!important;flex-direction:column!important;align-items:flex-end!important;justify-content:flex-start!important;gap:2px!important;min-height:20px!important;margin:0!important;text-align:right!important}
.connLine{display:flex!important;align-items:center!important;justify-content:flex-end!important;min-height:10px!important;gap:4px!important}
.connStack .status{font-size:8px!important;line-height:1!important;letter-spacing:.18px!important;font-weight:850!important}
.connStack .led{width:5px!important;height:5px!important;flex:0 0 5px!important;margin:0!important}
.card{padding:10px 11px!important;margin-bottom:8px!important}
.visitorCard{min-height:285px!important}
.label{margin-bottom:5px!important}
.inputrow{display:grid!important;grid-template-columns:minmax(0,1fr) 46px!important;gap:7px!important;align-items:stretch!important}
.buttoncell{width:46px!important;padding:0!important}
input,textarea{min-height:48px!important;padding:9px 11px!important;font-size:16px!important}
.buttoncell .primary,.buttoncell .worshipbtn{min-height:48px!important;width:46px!important;padding:0!important;font-size:0!important;border-radius:12px!important}
.buttoncell .primary:after,.buttoncell .worshipbtn:after{content:'+';font-size:25px;line-height:1;font-weight:900}
#visitorList{margin-top:8px!important;max-height:none!important;overflow:visible!important;min-height:150px!important}
#worshipList{margin-top:7px!important;max-height:none!important;overflow:visible!important}
.visitor{padding:6px 2px!important;line-height:1.15!important;font-size:15px!important;min-height:31px!important}
.visitorname{cursor:pointer!important;overflow-wrap:anywhere!important}
.visitorremove{width:30px!important}.x{font-size:19px!important}
.sendlist{margin-top:7px!important;min-height:42px!important;font-size:13px!important}
.actions{gap:6px!important;margin-bottom:8px!important}.action button{min-height:78px!important;padding:8px 4px!important}.action .ico{font-size:21px!important;margin-bottom:4px!important}
.footer{font-size:8px!important;padding-top:2px!important}
@media(max-width:620px){.app{padding:9px 9px calc(20px + env(safe-area-inset-bottom))!important}.brand{font-size:28px!important}.card{padding:9px 10px!important}.visitorCard{min-height:300px!important}#visitorList{min-height:160px!important}}
@media(max-width:370px){.brand{font-size:25px!important}.clock{font-size:13px!important}.connStack .status{font-size:7.5px!important}.visitorCard{min-height:280px!important}}


.templateGrid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:8px 0}.templateGrid:empty{display:none}.templateItem label{display:block;font-size:10px;font-weight:800;color:#cbd4df;margin-bottom:4px}.templateItem input{min-height:44px!important;font-size:15px!important}.modePill{display:inline-block;margin-top:4px;padding:3px 7px;border-radius:999px;border:1px solid rgba(255,255,255,.14);font-size:8px;color:#c9d2df;background:rgba(0,0,0,.15)}
.worshipGrid{display:grid;grid-template-columns:minmax(0,1fr) 52px;gap:8px;align-items:stretch}.worshipGrid input{min-width:0}.worshipProgress{min-height:18px;margin:0 0 6px;font-size:10px;line-height:1.45;color:#cbd4df}.worshipProgress b{color:#f7d774}.worshipProgress .editing{color:#53e59b;font-weight:800}.worshipMeta{display:block;font-size:11px;color:#f7d774;margin-top:3px}.worshipCheck{color:#53e59b;font-weight:900;margin-left:5px}@media(max-width:620px){.worshipGrid{grid-template-columns:1fr 48px}}

.orderHint{font-size:9px;color:#aab5c4;margin:3px 0 5px}.dragCell{display:table-cell;width:32px;vertical-align:middle}.dragHandle{border:0;background:transparent;color:#9ba9bb;font-size:19px;padding:3px 5px;cursor:grab;touch-action:none;user-select:none;-webkit-user-select:none}.dragHandle:active{cursor:grabbing}.sortableDragging{opacity:.72;background:rgba(71,104,204,.18);box-shadow:0 6px 18px rgba(0,0,0,.25)}.dragNoSelect{user-select:none;-webkit-user-select:none}.harpaCard{border-color:rgba(118,163,255,.28)}.harpaCurrent{background:rgba(120,31,45,.34)}.harpaDone{opacity:.68;text-decoration:line-through}.harpaMeta{display:block;font-size:11px;color:#b8c4d5;margin-top:2px}

/* HF3S-HF2: a Harpa sai da capa e abre em painel inferior. */
.harpaNumInput{display:grid;grid-template-columns:minmax(0,1fr) 72px;gap:10px;align-items:stretch}
.harpaNumInput .bigsend{min-height:56px;font-size:29px;padding:4px 8px}
.harpaSheetList{max-height:min(42dvh,360px);overflow-y:auto;margin-top:9px}
.harpaSheetList .visitor{font-size:17px}
#harpaSheet{overscroll-behavior-y:contain;touch-action:pan-y}
#harpaSheet .sheetBack{touch-action:none;user-select:none;-webkit-user-select:none;cursor:grab}
#harpaSheet .harpaSheetList{overscroll-behavior-y:contain;touch-action:pan-y;-webkit-overflow-scrolling:touch}
#harpaSheet .harpaSheetList .dragHandle{touch-action:none}


.teamYoutubeCard{display:block;border:1px solid #475569;background:#172232;border-radius:12px;margin:8px 0;overflow:hidden;max-width:440px}
.teamYoutubeLink{display:flex!important;align-items:center;gap:10px;color:#eef2ff!important;text-decoration:none!important}
.teamYoutubeLink img{display:block;width:116px;height:72px;object-fit:cover;background:#27364a;flex-shrink:0}
.teamYoutubeDesc{display:grid;gap:5px;padding:7px 8px 7px 0;font-size:12px;line-height:1.25;min-width:0;overflow-wrap:anywhere}
.teamYoutubeDesc strong{color:#ffb8ba}.teamYoutubeDesc small{font-size:10px;color:#a3b8d5}
@media(max-width:370px){.teamYoutubeLink img{width:95px;height:66px}.teamYoutubeDesc{font-size:10px}}

.teamBrand{background:none;border:0;padding:0;text-align:left;color:#fff;cursor:pointer;font-weight:800;font-size:inherit;letter-spacing:inherit}.teamBrand:focus-visible{outline:2px solid #8ab5ff;outline-offset:3px;border-radius:4px}
/* HF3T: aba interna discreta, sem poluir cadastro principal */
.teamTiny{margin-left:9px;border:0;background:transparent;color:#9da9c0;font-size:10px;text-decoration:underline;cursor:pointer}
.teamMessages{height:210px;overflow:auto;border:1px solid rgba(255,255,255,.15);border-radius:12px;background:rgba(0,0,0,.26);padding:8px;margin-bottom:10px}
.teamMessage{padding:7px 3px;border-bottom:1px solid rgba(255,255,255,.09);font-size:12px;word-break:break-word}.teamMessage small{color:#b8c4d3;display:block;margin-bottom:4px}.teamMessage a{color:#a9c9ff;display:block;overflow-wrap:anywhere}.sheet select{width:100%;border:1px solid rgba(255,255,255,.2);border-radius:11px;padding:10px;color:white;background:#1b2738;min-height:46px}

/* HF3T-RC3: Chat / Links com foco em leitura e compositor recolhivel. */
#teamSheet.teamCompactSheet{flex-direction:column;height:min(92dvh,800px);overflow:hidden;gap:7px}
#teamSheet .sheetBack{flex:none;min-height:23px}
.teamTop{display:flex;align-items:center;justify-content:space-between;gap:8px;flex:none}
#teamSheet .teamTop h2{margin:0;font-size:clamp(17px,3vw,22px)}
#teamClose{flex:none;border:1px solid rgba(255,255,255,.2);border-radius:9px;background:#202c3b;color:white;min-width:36px;min-height:34px}
.teamStatus{font-size:10px;color:#a4efca;flex:none;min-height:12px}
#teamSheet .teamMessages{height:auto;min-height:115px;flex:1;overflow-y:auto;margin:0;padding:6px 8px;overscroll-behavior:contain}
#teamSheet .teamMessage{border:1px solid rgba(255,255,255,.13);border-radius:12px;background:#151f2b;padding:9px;margin:6px 0;font-size:12px}
#teamSheet .teamMessage small{display:block;margin-bottom:4px;color:#a8b7cc}
.teamMsgActions{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px}
.teamMsgActions button{font-size:11px;border:1px solid #3a5066;border-radius:7px;background:#233346;color:#e6f0ff;padding:5px 8px;min-height:28px}
.teamComposeToggle{flex:none;width:100%;text-align:left;border:1px solid #485b76;border-radius:12px;background:#1a283c;color:#eef3ff;padding:10px 12px;font-size:12px;font-weight:bold;cursor:pointer}
.teamComposer{flex:none;max-height:53dvh;overflow-y:auto;border-top:1px solid #3b4b62;padding-top:4px}
.teamComposer .field{margin:4px 0}.teamComposer .field label{font-size:10px}
.teamComposer textarea{min-height:58px;max-height:96px}.teamComposer input,.teamComposer select{min-height:37px;font-size:13px;padding:7px 9px;border-radius:9px}
.teamComposeActions{display:flex;gap:7px;align-items:center}.teamComposeActions .bigsend{flex:1;min-height:40px;font-size:12px}.teamComposeActions button:last-child{border:1px solid #40516a;background:#1b2939;border-radius:9px;color:white;padding:10px;font-size:12px}
@media(max-width:600px){#teamSheet.teamCompactSheet{height:94dvh;max-height:94dvh;padding-bottom:calc(12px + env(safe-area-inset-bottom))}#teamSheet .teamMessages{min-height:90px}#teamSheet .teamYoutubeLink img{width:91px;height:61px}}

/* HF3T-RC3-HF2 — Chat / Links em tela quase completa, sem cabeçalho redundante. */
#teamSheet.teamCompactSheet{height:calc(100dvh - 7px)!important;max-height:calc(100dvh - 7px)!important;width:min(calc(100vw - 10px),1100px);max-width:1100px;gap:4px;padding:6px 11px calc(9px + env(safe-area-inset-bottom));border-radius:17px 17px 0 0}
#teamSheet .sheetBack{flex:none;width:96px;height:11px;min-height:11px;margin:0 auto;padding:0;display:block;border:0;touch-action:none;cursor:grab}
#teamSheet .sheetBack .handle{height:4px;width:43px;margin:3px auto 0;display:block}
#teamSheet .sheetBack .backHint{display:none!important}
#teamSheet .teamTop{height:27px;min-height:27px;padding:0;display:flex;justify-content:flex-end;align-items:center;flex:none}
#teamSheet .teamTop h2{display:none!important}
#teamSheet #teamClose{height:26px;min-height:26px;min-width:31px;border-radius:8px;font-size:17px;padding:1px 6px}
#teamSheet .teamStatus{display:none;min-height:0;margin:0;padding:0}
#teamSheet .teamStatus[data-error="true"]{display:block;min-height:15px;margin:1px 0 3px;color:#ffb6c4}
#teamSheet .teamMessages{flex:1;min-height:0!important;height:auto;overflow:auto;padding:4px 7px;margin:0;scrollbar-width:thin}
#teamSheet .teamComposeToggle{padding:10px 12px}
@media(max-width:600px){#teamSheet.teamCompactSheet{height:calc(100dvh - 5px)!important;max-height:calc(100dvh - 5px)!important;width:100vw;max-width:100vw;padding:5px 9px calc(8px + env(safe-area-inset-bottom));border-radius:17px 17px 0 0}}

/* HF3T-RC3-HF5-RC1: PWA fullscreen com feedback de sincronismo visivel. */
#teamSheet.teamCompactSheet{
  box-sizing:border-box;
  height:100dvh!important;max-height:100dvh!important;
  width:min(calc(100vw - 8px),1220px);max-width:1220px;
  gap:4px;padding:6px 9px calc(9px + env(safe-area-inset-bottom));
}
#teamSheet .teamTop{height:30px;min-height:30px}
#teamSheet #teamClose{min-height:30px;height:30px;min-width:34px}
#teamSheet .teamStatus{
  display:flex!important;align-items:center;flex:none;gap:7px;
  min-height:20px!important;margin:0 0 1px!important;padding:0 2px!important;
  color:#adeeca!important;font-size:12px;line-height:1.3;font-weight:650;
}
#teamSheet .teamStatus::before{
  content:"";flex:none;width:7px;height:7px;border-radius:50%;
  background:#47d88c;box-shadow:0 0 0 2px rgba(71,216,140,.13);
}
#teamSheet .teamStatus[data-sync="busy"]::before{background:#f4c873;animation:teamSyncPulse 1.1s ease-in-out infinite}
#teamSheet .teamStatus[data-sync="error"]{color:#ffb6c4!important}
#teamSheet .teamStatus[data-sync="error"]::before{background:#ef727a;box-shadow:0 0 0 2px rgba(239,114,122,.15)}
@keyframes teamSyncPulse{50%{opacity:.32;transform:scale(.8)}}
#teamSheet .teamMessages{flex:1;min-height:0!important;overflow-y:auto;scrollbar-width:thin;padding:3px 4px}
#teamSheet .teamMessage{padding:11px 10px;margin:5px 0 9px;font-size:13px}
#teamSheet .teamMessage .teamSinger{
  display:block;color:#f8fcff;font-size:clamp(17px,4.3vw,21px);
  font-weight:850;line-height:1.19;letter-spacing:.01em;overflow-wrap:anywhere;
  margin:5px 0 3px;text-shadow:0 1px 0 rgba(0,0,0,.25)
}
#teamSheet .teamMessage .teamHymn{
  display:block;font-size:13px;line-height:1.3;color:#cbdcf3;font-weight:650;
  overflow-wrap:anywhere;margin-bottom:5px
}
#teamSheet .teamMessage .teamBody{line-height:1.45;overflow-wrap:anywhere}
#teamSheet .teamYoutubeCard{max-width:100%}
#teamSheet .teamComposeToggle{padding:9px 11px;min-height:39px}
@media (max-width:600px){
  #teamSheet.teamCompactSheet{height:100dvh!important;max-height:100dvh!important;width:100vw;max-width:100vw;padding:4px 6px calc(7px + env(safe-area-inset-bottom))}
  #teamSheet .teamMessage{padding:9px 10px}
  #teamSheet .teamSinger{font-size:18px}
  #teamSheet .teamYoutubeLink img{width:96px;height:68px}
}


/* HF5-RC1: anexos no chat */
#teamSheet .teamAttachment{display:flex;align-items:center;gap:10px;border:1px solid #38516b;background:#182638;padding:11px;border-radius:10px;margin:8px 0;min-width:0}
#teamSheet .teamAttachment .teamAttachmentIcon{font-size:24px;flex:none}
#teamSheet .teamAttachment .teamAttachmentName{font-size:14px;font-weight:800;overflow-wrap:anywhere;color:#eff6ff}
#teamSheet .teamAttachment .teamAttachmentMeta{font-size:11px;color:#b6cbe0;margin-top:4px}
#teamSheet .teamFileCompose{border-top:1px solid #35485e;margin-top:13px;padding-top:12px;display:flex;flex-direction:column;gap:7px}
#teamSheet .teamFileCompose label{font-size:12px;font-weight:800;color:#d6e7f5}
#teamSheet .teamFileCompose input[type=file]{width:100%;max-width:100%;padding:8px;border:1px solid #516780;background:#101a28;color:#fff;border-radius:8px;font-size:12px}
#teamSheet .teamFileCompose button{background:#315f96;color:#fff;border:1px solid #6c92c3;border-radius:9px;padding:10px;font-weight:800}
#teamSheet #teamFileProgress{width:100%;height:9px;accent-color:#46ddb1}
#teamSheet #teamFileState{font-size:11px;color:#abc7dc}


/* HF5-RC3: melhor ajuste em telas estreitas, incluindo nomes longos de igrejas. */
.top{min-width:0;max-width:100%}.top .brand{min-width:0;max-width:calc(100% - 134px);overflow:hidden;text-overflow:ellipsis;font-size:clamp(18px,5vw,30px)!important}
.top .right{flex:none;max-width:134px}.connStack .status{overflow-wrap:anywhere}
#teamSheet .teamMessage{overflow-wrap:anywhere}
#teamSheet .teamSenderField input{min-height:41px!important}
#teamSheet .teamComposeToggle{font-size:13px;text-align:center;background:#243a53}
#teamSheet .teamPreview{width:100%;max-width:100%;max-height:45dvh;object-fit:contain;border-radius:9px;background:#0d1520;margin:8px 0}
#teamSheet .teamMediaPlayer{width:100%;max-width:100%;margin:8px 0}
#teamSheet .teamAttachment{min-width:0}
#teamSheet .teamAttachment > div{min-width:0}
@media(max-width:600px){.top .brand{max-width:calc(100% - 125px)}.top .right{max-width:125px}}

/* HF5-RC1: formulario de anexos nunca pode vazar do modal em smartphones. */
#teamSheet .teamComposer{max-height:min(62dvh,580px);min-height:0;overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin;}
@media(max-width:600px){#teamSheet .teamComposer{max-height:63dvh;padding-bottom:calc(8px + env(safe-area-inset-bottom))}}


/* HF5-RC4: chat compacto sem formularios permanentes, com midia dentro das mensagens. */
#teamSheet.teamCompactSheet{display:flex;flex-direction:column}
#teamSheet .teamMessages{min-height:0;flex:1 1 auto;overscroll-behavior:contain}
#teamSheet .teamDock{flex:0 0 auto;min-width:0;border-top:1px solid rgba(154,186,228,.21);padding:6px 1px 1px;background:#121d2b}
#teamSheet .teamQuickRow{display:flex;align-items:flex-end;gap:7px;min-width:0}
#teamSheet .teamAttachButton,#teamSheet .teamQuickSend,#teamSheet .teamFileClear{border:1px solid #42627e;background:#253a54;color:#fff;min-width:44px;height:45px;border-radius:12px;font-size:20px;cursor:pointer;flex:none}
#teamSheet .teamQuickSend{min-width:53px;background:#4768cc;border-color:#748ee0;font-size:23px;font-weight:800}
#teamSheet .teamQuickSend:disabled,#teamSheet .teamAttachButton:disabled{opacity:.55}
#teamSheet #teamBody{display:block;flex:1 1 auto;width:auto!important;min-width:0;height:45px;min-height:45px!important;max-height:112px;resize:none;overflow-y:auto;border-radius:13px!important;font-size:15px!important;line-height:1.3;padding:11px 10px!important;margin:0;background:#0c1420}
#teamSheet #teamFileInput{display:none!important}
#teamSheet .teamSelectedFile{display:flex;align-items:center;justify-content:space-between;gap:5px;font-size:11px;color:#d4e5fa;border:1px solid #416284;border-radius:9px;margin-bottom:6px;padding:5px 7px;min-width:0}
#teamSheet .teamSelectedFile span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#teamSheet .teamFileClear{min-width:27px;width:27px;height:26px;font-size:17px;border-radius:7px}
#teamSheet #teamIdentity[hidden]{display:none!important}
#teamSheet .teamIdentity{display:flex;align-items:center;gap:6px;min-width:0;border:1px solid #46617d;background:#20334b;border-radius:11px;padding:6px;margin-bottom:6px}
#teamSheet .teamIdentity label{font-size:10px;color:#cbdcf2;max-width:68px;line-height:1.15;font-weight:700}
#teamSheet .teamIdentity input{flex:1 1 auto;width:auto;min-width:0;min-height:37px!important;font-size:14px!important;padding:6px 8px!important;border-radius:8px!important}
#teamSheet .teamIdentity button{flex:none;min-width:62px;min-height:37px;border:1px solid #7d9fea;border-radius:8px;background:#496ac8;color:#fff;font-size:12px;font-weight:bold}
#teamSheet .teamChangeSender{border:1px solid #597189;border-radius:9px;background:#253b55;color:#e8f4ff;padding:8px 10px;font-size:12px}
#teamSheet .teamDockOptions{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-top:4px;min-height:23px}
#teamSheet .teamComposeToggle{width:auto;min-height:24px;padding:2px 7px;font-size:11px;background:none;border:0;color:#b6cbe2;font-weight:600;text-align:left;box-shadow:none}
#teamSheet .teamDockHint{font-size:10px;color:#9caec4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-align:right}
#teamSheet .teamComposer{flex:none;max-height:min(42dvh,340px);overflow-y:auto;overscroll-behavior:contain;padding:9px 6px;margin-top:3px;border:1px solid #3c506b;border-radius:11px;background:#182639}
#teamSheet .teamComposer .field{margin:6px 0}
#teamSheet .teamComposer .teamComposeActions{justify-content:flex-end}
#teamSheet .teamComposer .teamComposeActions button{font-size:12px;background:#263b56;border:1px solid #506b86;color:#fff;padding:8px 10px;border-radius:8px}
#teamSheet #teamFileProgress{display:block;width:100%;height:7px;margin:5px 0 0}
#teamSheet #teamFileProgress[hidden],#teamSheet #teamSelectedFile[hidden],#teamSheet #teamFileState[hidden]{display:none!important}
#teamSheet #teamFileState{font-size:10px;margin:3px 0 0;color:#c6ddf5}
#teamSheet .teamMsgActions button,#teamSheet .teamAttachmentAction{border:1px solid #3d5877!important;border-radius:9px!important;background:#253a52!important;color:#e4efff!important;padding:7px 10px!important;min-height:34px!important;font:600 12px Arial,sans-serif!important}
#teamSheet .teamAttachment{display:block!important;padding:9px!important}
#teamSheet .teamAttachmentHead{display:flex;align-items:center;gap:8px;min-width:0}
#teamSheet .teamAttachmentMedia{margin-top:8px;min-width:0}
#teamSheet .teamThumbButton{display:block;width:100%;padding:0;border:1px solid #354b62;border-radius:10px;background:#101a29;overflow:hidden;cursor:pointer}
#teamSheet .teamThumb{display:block;width:100%;max-height:225px;object-fit:contain;object-position:center;background:#101825}
#teamSheet .teamThumb.expanded{max-height:none;max-width:100%}
#teamSheet .teamAttachmentAction{display:inline-flex;align-items:center;justify-content:center;gap:8px;cursor:pointer}
#teamSheet .teamAttachmentMedia video,#teamSheet .teamAttachmentMedia audio{display:block;width:100%;max-width:100%;max-height:60dvh;background:#0b1625;border-radius:9px}
#teamSheet .teamAttachmentMedia audio{min-height:48px}
#teamSheet .teamMediaPlaceholder{display:flex;gap:12px;align-items:center;width:100%;min-height:68px;padding:12px;border:1px solid #38516c;border-radius:10px;background:#142235;color:#e5eef8;text-align:left;font:600 13px Arial,sans-serif;cursor:pointer}
#teamSheet .teamMediaPlaceholder .teamMediaIcon{font-size:24px;color:#93b9fc}
#teamSheet .teamMediaHint{display:block;color:#9fb7d1;font-weight:400;font-size:11px;margin-top:4px}
#teamSheet .teamMediaError{font-size:11px;color:#ffb7c3;margin-top:7px}
@media(max-width:600px){
 #teamSheet .teamDock{padding:5px 1px 0}
 #teamSheet .teamQuickRow{gap:5px}
 #teamSheet .teamAttachButton{min-width:43px}
 #teamSheet .teamQuickSend{min-width:48px}
 #teamSheet .teamThumb{max-height:192px}
 #teamSheet .teamComposer{max-height:42dvh}
}


/* HF5-RC4: compartilhamento e notificacoes discretas, com permissao explicita. */
#teamSheet .teamNotifSwitch,#teamSheet .teamChangeSender{display:inline-flex;align-items:center;justify-content:center;gap:6px}
#teamSheet .teamNotifSwitch{border:1px solid #597189;border-radius:9px;background:#253b55;color:#e8f4ff;padding:8px 10px;font-size:12px}
#teamSheet .teamNotifyHint{font-size:10px;line-height:1.5;color:#b1c5d9;max-width:480px}
#teamUnread[hidden]{display:none!important}
#teamUnread{display:inline-block;min-width:20px;padding:2px 5px;background:#db6067;color:#fff;border-radius:999px;font-size:10px;font-weight:900;text-align:center;margin-left:3px}
#teamSheet #teamIdentity[hidden]{display:none!important}

/* HF5-RC4-HF4: clipe articulado. Metal, olhos, palpebras e sobrancelhas independentes. */
#teamSheet .stageClipButton{position:relative;display:inline-flex;align-items:center;justify-content:center;width:65px;min-width:65px!important;height:68px;min-height:68px!important;flex:0 0 65px;padding:1px;border:1px solid #4f708f;border-radius:15px;background:linear-gradient(165deg,#294360,#16293e);overflow:visible;isolation:isolate;touch-action:manipulation;box-shadow:inset 0 1px 0 #6b88a23b}
#teamSheet .stageClipSprite{display:block;width:59px;height:79px;position:relative;pointer-events:none}
#teamSheet .stageClipSvg{display:block;width:100%;height:100%;overflow:visible}
#teamSheet .stageClipWire{fill:none;stroke-linecap:round;stroke-linejoin:round}
#teamSheet .stageClipWireEdge{stroke:#373c49;stroke-width:11}
#teamSheet .stageClipWireMetal{stroke:url(#stageClipSilver);stroke-width:8.8}
#teamSheet .stageClipWireLight{stroke:#fff;stroke-opacity:.75;stroke-width:1.8}
#teamSheet .stageClipWireShade{stroke:#172231;stroke-opacity:.35;stroke-width:1.2}
#teamSheet .stageClipBrow{fill:none;stroke:#1a1b22;stroke-width:7;stroke-linecap:round}
#teamSheet .stageClipOrbit{display:none;position:absolute;inset:2px;border-radius:14px;border:2px solid transparent;border-top-color:#8fe0ff;border-right-color:#90b9ff;pointer-events:none}
#teamSheet .stageClipBadge{display:none;position:absolute;top:-5px;right:-5px;min-width:18px;height:18px;border:1px solid #142032;border-radius:50%;background:#49ce98;color:#071d19;align-items:center;justify-content:center;font-size:12px;font-weight:900;line-height:1;pointer-events:none}
#teamSheet .stageClipButton[data-stage-clip="sending"] .stageClipOrbit{display:block;animation:stageClipSpin 1.05s linear infinite}
#teamSheet .stageClipButton[data-stage-clip="success"] .stageClipBadge{display:flex}
#teamSheet .stageClipButton[data-stage-clip="success"] .stageClipBadge:before{content:'✓'}
#teamSheet .stageClipButton[data-stage-clip="error"] .stageClipBadge{display:flex;background:#ffb0b9;color:#591b27}
#teamSheet .stageClipButton[data-stage-clip="error"] .stageClipBadge:before{content:'!'}
#teamSheet .stageClipButton[data-stage-clip="notice"] .stageClipBadge{display:flex;background:#ffcc71;color:#53350b}
#teamSheet .stageClipButton[data-stage-clip="notice"] .stageClipBadge:before{content:'•';font-size:19px}
#teamSheet .stageClipButton[data-stage-clip="notice"][data-stage-paused="false"] .stageClipBadge{animation:stageClipCue .45s ease-in-out 3}
@keyframes stageClipCue{50%{opacity:.42;transform:scale(.88)}}
@media(prefers-reduced-motion:reduce){#teamSheet .stageClipBadge{animation:none!important}}

#teamSheet .stageClipButton:focus{outline:2px solid #90d4ff;outline-offset:3px}
#teamSheet .stageClipButton:focus:not(:focus-visible){outline:none}
#teamSheet .stageClipButton:focus-visible{outline:2px solid #90d4ff;outline-offset:3px}
#teamSheet .stageClipButton[data-stage-paused="true"] .stageClipOrbit{animation-play-state:paused}
@keyframes stageClipSpin{to{transform:rotate(360deg)}}
@media(max-width:380px){#teamSheet .stageClipButton{width:57px;min-width:57px!important;height:63px;min-height:63px!important;flex-basis:57px}#teamSheet .stageClipSprite{width:54px;height:72px}}
@media(prefers-reduced-motion:reduce){#teamSheet .stageClipOrbit{animation:none!important}}


/* HF6: Playback deste navegador dentro do Chat / Links (sem aba separada). */
#teamSheet .teamPlaybackInline[hidden]{display:none!important}
#teamSheet .teamPlaybackInline{flex:0 0 auto;max-height:min(46dvh,420px);overflow-y:auto;overscroll-behavior:contain;padding:7px;border:1px solid #496b91;background:#14243a;border-radius:11px;margin:3px 4px 7px}
#teamSheet .teamPlaybackHeader{display:flex;align-items:center;justify-content:space-between;gap:8px}
#teamSheet .teamPlaybackHeader strong{font-size:12px;color:#e6f1ff}
#teamSheet .teamPlaybackInline{padding:5px 7px;margin:1px 4px 5px}
button[data-shared-playback-tone=playing],#teamSheet .teamMsgActions button.teamIosTransport[data-shared-playback-tone=playing]{box-shadow:0 0 0 2px #62f5a5,0 0 16px 3px rgba(73,246,149,.62),inset 0 0 6px rgba(73,246,149,.62)!important}
button[data-shared-playback-tone=stopped],#teamSheet .teamMsgActions button.teamIosTransport[data-shared-playback-tone=stopped]{box-shadow:0 0 0 2px #ff718d,0 0 16px 3px rgba(255,84,122,.60),inset 0 0 6px rgba(255,84,122,.60)!important}
button[data-shared-playback-tone=waiting],#teamSheet .teamMsgActions button.teamIosTransport[data-shared-playback-tone=waiting]{box-shadow:0 0 0 2px #ffd37a,0 0 16px 3px rgba(255,192,71,.52),inset 0 0 6px rgba(255,192,71,.52)!important}
#teamSheet .teamPlaybackInline[data-media=idle] .teamPlaybackFrame{height:90px}
#teamSheet .teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:220px}
#teamSheet .teamPlaybackHeader button{font-size:11px;padding:5px 7px}
#teamSheet .teamPlaybackHeader{min-height:30px}
#teamSheet .teamPlaybackHeader button,#teamSheet .teamPlaybackToggle{border:1px solid #527bb1;border-radius:8px;padding:8px 10px;background:#294968;color:#fff;font-size:12px;font-weight:750;cursor:pointer}
#teamSheet .teamPlaybackHint{font-size:11px;color:#b7cbe5;line-height:1.4;margin:6px 0}
#teamSheet .teamPlaybackFrame{display:block;width:100%;height:105px;border:0;border-radius:9px;background:transparent;transition:height .2s}
#teamSheet .teamPlaybackInline[data-media=pair] .teamPlaybackFrame{height:180px}
#teamSheet .teamPlaybackInline[data-media=audio] .teamPlaybackFrame{height:135px}
#teamSheet .teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:315px}
#teamSheet .teamPlaybackInline .teamPlaybackHint{display:none}
#teamSheet .teamPlaybackActions{display:flex;gap:7px;align-items:center;flex-wrap:wrap}
@media(max-width:600px){#teamSheet .teamPlaybackInline{max-height:48dvh}#teamSheet .teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:300px}}


/* HF7: chat publico alinhado com o layout aprovado do operador; responsivo. */
#teamSheet.teamCompactSheet{background:linear-gradient(146deg,#172d47 0%,#091827 70%,#112e48 100%);border:1px solid #3f638a;border-radius:17px;box-shadow:0 20px 70px rgba(0,0,0,.45)}
#teamSheet .teamStatus{color:#a7edcf;font-size:11px;padding:0 8px 3px;letter-spacing:.01em}
#teamSheet .teamMessages{border:1px solid #355475;border-radius:12px;background:rgba(4,15,30,.55);padding:7px 10px;scrollbar-width:thin}
#teamSheet .teamMessage{position:relative;background:linear-gradient(124deg,#1b3553,#11283f);border:1px solid #40648e;border-radius:13px;padding:11px;margin:6px 0 12px;box-shadow:0 3px 12px rgba(0,0,0,.16);overflow-wrap:anywhere}
#teamSheet .teamMessage small{font-size:11px;color:#b3c9df;padding-right:28px}
#teamSheet .teamOwnDelete{position:absolute;right:7px;top:7px;width:29px;height:29px;border:1px solid #805563;border-radius:8px;background:#392533;color:#ffbec7;font-size:20px;line-height:1;cursor:pointer}
#teamSheet .teamSinger{font-size:clamp(17px,3.4vw,21px);line-height:1.15}
#teamSheet .teamMessage .teamHymn{font-size:13px;color:#d7e9fa}
#teamSheet .teamYoutubeCard{max-width:100%;border:1px solid #40658f;border-radius:11px;background:#132941;overflow:hidden}
#teamSheet .teamYoutubeLink{min-width:0;gap:8px}
#teamSheet .teamYoutubeLink img{width:clamp(88px,22vw,122px);height:72px;object-fit:cover}
#teamSheet .teamYoutubeDesc{min-width:0;word-break:break-word}
#teamSheet .teamMsgActions{gap:6px;margin-top:8px}
#teamSheet .teamMsgActions button{border:1px solid #4a6c91;border-radius:8px;background:#284564;color:#f1f7ff;padding:7px 10px;min-height:34px;font-weight:650}
#teamSheet .teamMsgActions button:focus-visible,#teamSheet .teamQuickSend:focus-visible{outline:2px solid #90c7ff;outline-offset:2px}
#teamSheet .teamDock{background:linear-gradient(160deg,#172d48,#0f2139);border:1px solid #345779;border-radius:13px;padding:7px 9px 8px;box-shadow:0 -2px 12px rgba(0,0,0,.17)}
#teamSheet .teamQuickRow{gap:8px;align-items:center}
#teamSheet .teamQuickRow textarea{min-width:0;border-radius:11px;border:1px solid #52769c;background:#0a192b;color:#f4f7ff}
#teamSheet .teamQuickSend{background:#2e62d6;border-color:#629cff;border-radius:11px}
#teamSheet .teamPlaybackInline{background:#132d48;border:1px solid #456a93;box-shadow:inset 0 1px rgba(255,255,255,.05)}
#teamSheet .teamPlaybackHeader strong{color:#bad7ff}
#teamRoleCard{margin:8px 0;padding:8px 10px}
#teamRoleCard[hidden]{display:none!important}
#teamComposer[data-mode="editing"] #teamRoleCard,#teamComposer[data-mode="edit"] #teamRoleCard{display:none!important}
#teamRoleCard .teamRemoteRow{margin:4px 0}
#teamRoleAsk[hidden]{display:none!important}
#teamSheet .teamPlaybackActions button,#teamSheet .teamPlaybackToggle{background:#2d517d;border-color:#4e83b9}
@media(max-width:560px){
 #teamSheet.teamCompactSheet{height:min(96dvh,1000px);max-width:100%;border-radius:12px}
 #teamSheet .sheetBack{height:33px;min-height:33px}
 #teamSheet .teamMessage{padding:9px 8px;margin:5px 0 10px}
 #teamSheet .teamYoutubeLink img{width:90px;height:66px}
 #teamSheet .teamMsgActions button{font-size:11px;padding:6px 8px}
 #teamSheet .teamDock{padding:6px}
 #teamSheet .teamQuickRow{gap:5px}
 #teamSheet .teamQuickRow textarea{font-size:14px}
}
@media(prefers-reduced-motion:reduce){#teamSheet .teamMessage,#teamSheet .teamMsgActions button{transition:none!important}}


/* HF17: vidro Chat/Links aprovado no ASUS - sem wallpaper de demonstracao. */
#teamSheet.teamCompactSheet.teamGlassWall{
 isolation:isolate;overflow:hidden;background:#15273b!important;
 -webkit-backdrop-filter:none!important;backdrop-filter:none!important
}
#teamSheet.teamGlassWall::before{
 content:"";position:absolute;inset:-14px;pointer-events:none;z-index:-2;
 background-image:var(--team-glass-wall);background-size:cover;background-position:center;
 -webkit-filter:blur(11px);filter:blur(11px)
}
#teamSheet.teamGlassWall::after{
 content:"";position:absolute;inset:0;pointer-events:none;z-index:-1;
 background:linear-gradient(155deg,rgba(9,20,35,.29),rgba(9,20,35,.53))
}
#teamSheet.teamGlassWall .teamMessages{background:rgba(4,16,31,.24)}
#teamSheet.teamGlassWall .teamDock{background:rgba(10,27,44,.80)}
#teamSheet.teamGlassWall #teamComposer{background:rgba(10,27,44,.80)}
body.compat #teamSheet.teamGlassWall::before{
 -webkit-filter:none;filter:none;opacity:.27
}

/* HF10: edicao usa apenas campo principal, vinculo por nome; opcoes do aparelho isoladas. */
#teamSheet #teamComposer{max-height:min(32dvh,230px);padding:8px 10px;margin-top:2px}
#teamSheet #teamComposer[data-mode="edit"] #teamDeviceOptions{display:none!important}
#teamSheet #teamComposer[data-mode="settings"] .teamComposeActions{justify-content:flex-end}
#teamSheet #teamComposer .teamDeviceControls{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
#teamSheet #teamComposer .teamDeviceControls button{font-size:11px;min-height:33px;padding:6px 9px}
#teamSheet #teamTargetField{display:block;max-width:520px;margin:2px 0 5px}
#teamSheet #teamTargetField label{font-size:11px;letter-spacing:0;text-transform:none;color:#cddcf0}
#teamSheet #teamTargetField select{min-height:39px;padding:6px 10px;background:#0d1b2c;border-color:#577ca4}
#teamSheet #teamComposer[data-mode="edit"]{max-height:145px;overflow-y:auto}
#teamSheet #teamComposer[data-mode="edit"] #teamCancelEdit{min-height:30px;font-size:11px}
#teamSheet #teamBody[readonly]{opacity:.75}
@media(max-width:600px){#teamSheet #teamComposer{max-height:30dvh}#teamSheet #teamComposer[data-mode="edit"]{max-height:140px}}

/* HF12 PWA-SCROLL-HF1: chat rola internamente; somente a alca superior inicia fechamento. */
#teamSheet.teamCompactSheet{overscroll-behavior:contain;touch-action:pan-y;}
#teamSheet .sheetBack{width:100%;height:44px;min-height:44px;margin:0;padding:0;display:flex;align-items:center;justify-content:center;touch-action:none;cursor:grab;user-select:none;-webkit-user-select:none;}
#teamSheet .sheetBack .handle{width:53px;height:5px;margin:0;border-radius:999px;background:#a7b7cd;}
#teamSheet .teamTop{display:none!important;}
#teamSheet .teamMessages,#teamSheet .teamComposer{overscroll-behavior-y:contain;touch-action:pan-y;-webkit-overflow-scrolling:touch;}


/* HF11 — visual iOS compacto: não oculta iframe YouTube em reprodução. */
#teamSheet .teamPlaybackInline{background:linear-gradient(135deg,rgba(31,51,80,.82),rgba(16,32,55,.93))!important;border:1px solid rgba(170,198,236,.24)!important;border-radius:16px!important;box-shadow:inset 0 1px rgba(255,255,255,.10);padding:7px 10px!important;margin:1px 2px 7px!important;overflow:hidden!important;max-height:none!important}
#teamSheet .teamPlaybackHeader{min-height:25px!important;gap:8px;flex-wrap:wrap}
#teamSheet .teamPlaybackHeader strong{font-size:12px!important;font-weight:750;color:#e5f1ff!important}
#teamSheet .teamPlaybackSmallLabel{font-size:10px;color:#9dbee8;white-space:nowrap}
#teamSheet .teamPlaybackInline[data-media=idle] .teamPlaybackFrame{height:84px!important}
#teamSheet .teamPlaybackInline[data-media=pair] .teamPlaybackFrame{height:148px!important}
#teamSheet .teamPlaybackInline[data-media=audio] .teamPlaybackFrame{height:117px!important}
#teamSheet .teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:245px!important;min-height:220px!important}
#teamSheet .teamMsgActions{display:flex;gap:6px!important;align-items:center;flex-wrap:wrap}
#teamSheet .teamMsgActions button.teamIosTransport{min-height:36px!important;border-radius:999px!important;padding:7px 13px!important;background:linear-gradient(180deg,rgba(120,150,192,.25),rgba(63,95,137,.30))!important;border:1px solid rgba(205,225,255,.30)!important;color:#f1f6ff!important;box-shadow:inset 0 1px 0 rgba(255,255,255,.18),0 3px 9px rgba(3,10,22,.19)!important;font:700 12px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif!important;transition:transform .12s ease,opacity .16s ease,background .16s ease}
#teamSheet .teamMsgActions button.teamIosPrimary{background:linear-gradient(160deg,#3b83e8,#2258bb)!important;border-color:#78b4ff!important}
#teamSheet .teamMsgActions button.teamIosTransport:active{transform:scale(.94)}
#teamSheet .teamMsgActions button.teamIosTransport:disabled{opacity:.52;cursor:wait}
#teamSheet .teamMsgActions button:not(.teamIosTransport){border-radius:999px!important;background:rgba(133,164,205,.12)!important;border:1px solid rgba(205,225,255,.20)!important;min-height:34px!important}
#teamSheet .teamDeviceControls .teamPlaybackStopSettings{border:1px solid rgba(253,150,159,.45);background:rgba(113,33,50,.36);color:#ffd2d5;border-radius:12px;padding:8px 11px;min-height:37px}
@media(max-width:600px){
 #teamSheet .teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:224px!important;min-height:220px!important}
 #teamSheet .teamPlaybackInline{padding:6px 8px!important}
 #teamSheet .teamMsgActions button.teamIosTransport{padding:7px 11px!important;font-size:11px!important}
}
@media(prefers-reduced-motion:reduce){#teamSheet .teamMsgActions button.teamIosTransport{transition:none!important}}


/* HF12: sem barras de rolagem aninhadas; iframe do YouTube permanece visivel >= 200x200. */
#teamSheet .teamPlaybackInline{max-height:none!important;overflow:hidden!important;flex-shrink:0!important;padding:4px 8px!important;margin:0 2px 4px!important;border-radius:13px!important}
#teamSheet .teamPlaybackHeader{min-height:20px!important;margin:0 0 3px!important}
#teamSheet .teamPlaybackHeader strong{font-size:11px!important}
#teamSheet .teamPlaybackSmallLabel{font-size:10px!important}
#teamSheet .teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:218px!important;min-height:210px!important;max-height:218px!important;overflow:hidden!important}
#teamSheet .teamPlaybackInline[data-media=pair] .teamPlaybackFrame{height:156px!important;min-height:0!important}
#teamSheet .teamPlaybackInline[data-media=idle] .teamPlaybackFrame{height:81px!important;min-height:0!important}
#teamSheet .teamPlaybackInline[data-media=audio] .teamPlaybackFrame{height:75px!important;min-height:0!important}
#teamSheet .teamMessages{min-height:0;flex:1 1 auto!important;overflow-y:auto!important}
#teamSheet .teamMsgActions button.teamIosTransport{min-height:38px!important;min-width:72px!important;touch-action:manipulation}
#teamSheet .teamIosToggle[data-playing="yes"]{background:linear-gradient(160deg,#395a91,#20406d)!important;border-color:#83b5ff!important}
#teamSheet .teamAdminCard{display:grid;gap:7px;border:1px solid #426891;border-radius:12px;background:#0e223a;padding:10px;margin:7px 0;color:#e9f4ff}
#teamSheet .teamAdminCard[hidden]{display:none!important}
#teamSheet .teamAdminCard input{min-width:0;max-width:100%;background:#09192c;border:1px solid #547ea6;color:white;padding:9px;border-radius:9px;font-size:14px}
#teamSheet .teamAdminCard .teamAdminButtons{display:flex;gap:7px;flex-wrap:wrap}
#teamSheet .teamAdminCard button{border:1px solid #547da8;border-radius:999px;background:#29486a;color:#f7fbff;padding:8px 12px;min-height:38px}
#teamSheet .teamAdminCard button.teamInstallNow{background:#2b65ce;border-color:#84b8ff}
#teamSheet .teamAdminCard button:disabled{opacity:.5}
#teamSheet #teamAdminStatus{white-space:pre-line;font-size:11px;line-height:1.4;color:#c8e2f4}
@media(max-width:600px){
 #teamSheet.teamCompactSheet{height:calc(100dvh - 12px)!important;max-height:100dvh!important}
 #teamSheet .sheetBack{height:25px!important;min-height:25px!important}
 #teamSheet .teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:218px!important;min-height:210px!important}
 #teamSheet .teamPlaybackInline{padding:4px 6px!important}
 #teamSheet .teamMsgActions button.teamIosTransport{padding:8px 12px!important;font-size:12px!important}
 #teamSheet .teamQuickRow{align-items:center!important}
 #teamSheet .stageClipButton{width:48px!important;min-width:48px!important;height:50px!important;min-height:50px!important;flex-basis:48px!important;border-radius:12px!important}
 #teamSheet .stageClipSprite{width:43px!important;height:53px!important}
 #teamSheet #teamBody{height:45px;min-height:45px!important;max-height:94px!important}
 #teamSheet .teamQuickSend{height:47px!important;min-height:47px!important;min-width:47px!important}
 #teamSheet .teamDock{padding:4px 5px!important}
}

/* HF13 — responsive chat, quiet operator settings, mobile-first controls. */
#teamSheet #teamComposer[data-mode="settings"]{position:absolute!important;bottom:calc(81px + env(safe-area-inset-bottom));left:8px;right:8px;z-index:12;max-height:min(67dvh,540px)!important;overflow:auto!important;border:1px solid #4e7399;border-radius:15px;box-shadow:0 16px 40px rgba(0,0,0,.55);background:#112945}
#teamSheet #teamComposer[data-mode="edit"]{position:static!important}
#teamSheet .teamDeviceControls{display:grid!important;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:6px!important}
#teamSheet .teamDeviceControls button{min-width:0;white-space:normal}
#teamSheet .teamAdminCard{border:1px solid rgba(135,171,211,.23);background:rgba(12,30,51,.95);padding:10px!important;margin:5px 0!important}
#teamSheet .teamAdminCard label,#teamSheet .teamAdminCard small{display:block;font-size:11px;color:#a9c1da}
#teamSheet .teamAdminCard strong{font-size:13px}
#teamSheet .teamRemoteRow{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
#teamSheet .teamUpdateAuth{border-top:1px solid #34516a;padding-top:7px}#teamSheet .teamUpdateAuth summary{cursor:pointer;color:#b9d5ff;font-size:12px;padding:6px 0}#teamSheet .teamRemoteOperator{border-top:1px solid #34516a;padding-top:7px}#teamSheet .teamRemoteOperator summary{cursor:pointer;font-size:12px;color:#b9d5ff;padding:6px 0}#teamSheet .teamRemoteRow input{flex:1;min-width:130px;max-width:250px}
#teamSheet #teamRemoteStatus,#teamSheet #teamRemoteExpires{font-size:12px;line-height:1.5}
#teamSheet .teamMessage{padding:8px!important;margin:3px 0 7px!important;border-radius:11px!important}
#teamSheet .teamPlaybackInline{border-radius:10px!important}
#teamSheet .teamYoutubeCard{margin-top:5px}
#teamSheet .teamMsgActions{gap:5px!important;margin-top:5px!important}
#teamSheet .teamMsgActions button{min-height:34px!important}
#teamSheet .teamDock{margin-top:2px!important}
@media(max-width:600px){
 #teamSheet.teamCompactSheet{gap:3px!important}
 #teamSheet .teamStatus{font-size:10px!important;padding:0 4px 2px!important}
 #teamSheet .teamPlaybackHeader{min-height:18px!important}
 #teamSheet .teamPlaybackInline[data-media=video] .teamPlaybackFrame{height:208px!important;min-height:200px!important;max-height:208px!important}
 #teamSheet .teamMessage{padding:7px!important}
 #teamSheet .teamMsgActions{gap:5px!important}
 #teamSheet .teamMsgActions button.teamIosTransport{min-width:64px!important;padding:7px 9px!important}
 #teamSheet .teamDeviceControls{grid-template-columns:1fr 1fr!important}
 #teamSheet .teamDeviceControls button{font-size:11px!important;padding:6px!important;min-height:38px!important}
 #teamSheet .teamDock{padding:4px!important}
 #teamSheet .teamQuickRow{gap:4px!important}
 #teamSheet .stageClipButton{width:42px!important;min-width:42px!important;height:44px!important;min-height:44px!important;flex-basis:42px!important}
 #teamSheet .stageClipSprite{width:37px!important;height:45px!important}
 #teamSheet #teamBody{min-height:42px!important;height:42px!important}
 #teamSheet .teamQuickSend{height:44px!important;min-height:44px!important;min-width:44px!important}
}

/* HF14 UI/media candidate: preview minimal and fullscreen-on-demand, no server codecs. */
#teamSheet .teamMediaLightbox[hidden]{display:none!important}
#teamSheet .teamMediaLightbox{position:absolute;inset:0;z-index:35;display:flex;flex-direction:column;background:rgba(8,17,31,.985);padding:max(12px,env(safe-area-inset-top)) 12px max(16px,env(safe-area-inset-bottom));gap:10px;border-radius:16px}
#teamSheet .teamMediaLightboxHead{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:45px}
#teamSheet .teamMediaLightboxHead strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#e8f5ff;font-size:14px}
#teamSheet .teamMediaLightboxHead button{border:1px solid #5b7899;border-radius:999px;padding:9px 13px;background:#23405e;color:#f4f9ff;min-height:40px}
#teamSheet .teamMediaLightboxBody{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;overflow:auto}
#teamSheet .teamMediaLightboxBody img{display:block;max-width:100%;max-height:100%;object-fit:contain}
#teamSheet .teamMediaLightboxBody video{width:100%;max-height:100%;max-width:100%;background:#000}
#teamSheet .teamAttachmentMedia{margin-top:5px!important}
#teamSheet .teamAttachmentMedia .teamThumbButton{max-width:170px;border-radius:10px;min-height:70px}
/* HF14 media layout refinement: media cards compact on mobile and desktop. */
#teamSheet .teamAttachment{display:flex!important;flex-wrap:wrap!important;align-items:center!important;gap:8px 12px!important;padding:8px!important;max-width:100%!important;min-height:0!important}
#teamSheet .teamAttachmentHead{flex:1 1 210px;max-width:100%;align-self:flex-start;min-width:0!important}
#teamSheet .teamAttachmentHead>div{min-width:0!important}
#teamSheet .teamAttachmentName{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;overflow-wrap:normal!important}
#teamSheet .teamAttachmentMeta{font-size:11px!important;line-height:1.3}
#teamSheet .teamAttachmentMedia{width:158px!important;max-width:100%;flex:0 0 158px;align-self:center;margin:0!important;min-width:0!important}
#teamSheet .teamAttachmentMedia .teamThumbButton{width:100%;max-width:158px!important;min-height:0!important;aspect-ratio:4/3;display:flex!important;align-items:center;justify-content:center;border:1px solid #4d7199!important;background:#0b182a!important;overflow:hidden}
#teamSheet .teamAttachmentMedia .teamThumb{width:100%;height:100%;max-height:118px!important;object-fit:contain!important;object-position:center;background:#0b182a}
#teamSheet .teamAttachmentMedia .teamMediaPlaceholder{width:158px!important;min-height:64px!important;max-width:100%;padding:8px!important;gap:6px!important}
#teamSheet .teamAttachmentMedia .teamMediaPlaceholder .teamMediaIcon{font-size:19px!important;flex:none}
#teamSheet .teamAttachmentMedia .teamMediaHint{font-size:10px!important;margin-top:3px;line-height:1.35}
#teamSheet .teamAttachmentMedia .teamMediaError{font-size:11px;line-height:1.4;max-width:230px}
#teamSheet .teamMediaLightboxBody{overscroll-behavior:contain!important}
#teamSheet .teamMediaLightboxBody img{max-height:calc(100dvh - 160px)!important;object-fit:contain!important}
@media(max-width:600px){
 #teamSheet .teamAttachment{gap:7px!important;padding:7px!important}
 #teamSheet .teamAttachmentHead{flex:1 1 150px!important}
 #teamSheet .teamAttachmentMedia{width:112px!important;flex-basis:112px!important}
 #teamSheet .teamAttachmentMedia .teamThumbButton{max-width:112px!important;aspect-ratio:4/3}
 #teamSheet .teamAttachmentMedia .teamThumb{max-height:84px!important}
 #teamSheet .teamAttachmentMedia .teamMediaPlaceholder{max-width:112px!important;width:112px!important;min-height:60px!important}
}

#teamSheet .teamAttachmentMedia .teamThumb{max-height:112px!important;object-fit:cover!important}
#teamSheet .teamAttachmentMedia .teamMediaPlaceholder{min-height:54px;padding:8px 10px}
#teamSheet .teamAttachmentMedia .teamMediaPlaceholder .teamMediaIcon{font-size:21px}
#teamSheet .teamAttachment{padding:7px!important;margin:6px 0!important}
#teamSheet .teamAttachmentIcon{font-size:19px!important}
#teamSheet .teamAttachmentName{font-size:13px!important}
#teamSheet .teamAttachmentMeta{font-size:10px!important}
@media(max-width:600px){#teamSheet .teamAttachmentMedia .teamThumbButton{max-width:145px}#teamSheet .teamAttachmentMedia .teamThumb{max-height:95px!important}}
</style></head><body>
<div class="bg"></div><div class="shade"></div>
<div id="loginWrap" class="loginWrap"><div class="glass loginCard"><h2>AD Madureira</h2><p>Use o QR oficial da igreja para entrar automaticamente. O código abaixo fica apenas como acesso de suporte.</p><input id="code" type="password" autocomplete="current-password" placeholder="Código"><button id="loginBtn" class="primary">Entrar</button><div id="loginMsg" class="loginMsg"></div></div></div>
<div id="app" class="app" style="display:none">
<div class="top"><button type="button" id="churchName" class="brand teamBrand" aria-label="Abrir Chat e Links da equipe" title="Abrir Chat / Links da equipe">AD Madureira</button><div class="right"><span id="clock" class="clock">--:--</span><div class="connStack"><div class="connLine"><span id="pcLed" class="led"></span><span id="pcConn" class="status">PC OFFLINE</span></div><div class="connLine"><span id="serverLed" class="led"></span><span id="serverConn" class="status">SERVIDOR CONECTANDO</span></div></div><button id="logoutBtn" class="topLogout">Sair</button></div></div>
<div class="glass card visitorCard"><div class="label">NOME DO VISITANTE</div><div class="inputrow"><div class="inputcell"><input id="visitorName" maxlength="60" autocomplete="off" placeholder="Digite o nome"></div><div class="buttoncell"><button id="addVisitor" class="primary" aria-label="Adicionar visitante">+</button></div></div><div id="visitorList" class="visitorlist"></div></div>
<div class="glass card opportunity"><div class="label">OPORTUNIDADE DE LOUVOR</div><div id="worshipProgress" class="worshipProgress"></div><div class="worshipGrid"><input id="worshipName" maxlength="60" autocomplete="off" enterkeyhint="next" placeholder="Nome de quem vai louvar"><button id="addWorship" class="worshipbtn" aria-label="Avançar oportunidade de louvor">+</button></div><div class="orderHint">⋮⋮ Segure o marcador e arraste para mudar a ordem.</div><div id="worshipList" class="visitorlist"></div></div><div class="actions"><div class="action"><button id="openAlert"><span class="ico">⚠</span>ALERTA</button></div><div class="action"><button id="openVehicle"><span class="ico">🚗</span>VEÍCULO</button></div><div class="action"><button id="openHarpa"><span class="ico">♫</span>HARPA CRISTÃ</button></div></div>
<div class="footer">AD Madureira • R18.6-RP1-HF3T-RC3-HF5-RC4-HF4 <span id="modePill" class="modePill">INTERNET</span> <button id="openTeam" class="teamTiny" type="button">Equipe · Chat / Links <span id="teamUnread" hidden aria-label="Mensagens não lidas"></span></button></div></div>
<div id="toast" class="toast"></div><div id="sheetShade" class="sheetShade"></div>
<div id="alertSheet" class="sheet"><button type="button" class="sheetBack"><span class="handle"></span><span class="backHint">Deslize para baixo para voltar</span></button><h2>Enviar Alerta</h2><div id="alertPresets"></div><div class="field"><label>ALERTA PERSONALIZADO</label><textarea id="customAlert" maxlength="300" placeholder="Digite o alerta"></textarea></div><div class="sendRow"><button id="sendCustomAlert" class="bigsend">ENVIAR ALERTA</button><button id="strobeAlert" class="strobe" type="button" aria-pressed="false">⚡</button></div><button class="cancel" data-close="1">Voltar</button></div>
<div id="vehicleSheet" class="sheet"><button type="button" class="sheetBack"><span class="handle"></span><span class="backHint">Deslize para baixo para voltar</span></button><h2>Alerta de Veículo</h2><div class="field"><label>PLACA</label><input id="plate" maxlength="16" placeholder="ABC1D23"></div><div class="field"><label>MODELO</label><input id="model" maxlength="50" placeholder="Ex.: Corolla"></div><div class="field"><label>COR</label><input id="color" maxlength="30" placeholder="Ex.: Branco"></div><div class="field"><label>PROBLEMA / AVISO</label><input id="problem" maxlength="200" placeholder="Ex.: Farol aceso"></div><div class="sendRow"><button id="sendVehicle" class="bigsend">ENVIAR PARA A TELA</button><button id="strobeVehicle" class="strobe active" type="button" aria-pressed="true">⚡</button></div><button class="cancel" data-close="1">Voltar</button></div>
<div id="harpaSheet" class="sheet"><button type="button" class="sheetBack"><span class="handle"></span><span class="backHint">Deslize para baixo para voltar</span></button><h2>Harpa Cristã</h2><div class="field"><label>NÚMERO DO HINO</label><div class="harpaNumInput"><input id="harpaNumber" type="text" inputmode="numeric" pattern="[0-9]*" maxlength="4" placeholder="Ex.: 412" autocomplete="off"><button id="addHarpaNumber" class="bigsend" type="button">+</button></div></div><div class="orderHint">Hinos cadastrados — arraste para alterar a ordem.</div><div id="harpaList" class="visitorlist harpaSheetList"></div><button class="cancel" data-close="1">Voltar</button></div>
<div id="teamSheet" class="sheet teamCompactSheet" style="display:none" aria-label="Chat / Links da equipe"><button class="sheetBack" type="button"><span class="handle"></span><span class="backHint">Deslize para baixo para voltar</span></button>
<div class="teamTop"><h2 class="srOnly">Chat / Links</h2><button id="teamClose" type="button" aria-label="Fechar chat">✕</button></div>
<div id="teamStatus" class="teamStatus" role="status">Conectando...</div>
<div id="teamPlaybackInline" class="teamPlaybackInline" hidden aria-label="Playback deste navegador">
  <div class="teamPlaybackHeader"><strong id="teamPlaybackStatusLabel">● PC Playback · Aguardando</strong><span class="teamPlaybackSmallLabel">Receptor autorizado</span></div>
  <p class="teamPlaybackHint">Insira o código gerado no plugin, ative áudio e vídeo e mantenha esta PWA aberta. Só este navegador pareado reproduzirá os comandos do operador.</p>
  <iframe id="teamPlaybackFrame" class="teamPlaybackFrame" title="Receptor de áudio e vídeo do Stage Companion" allow="autoplay; encrypted-media; fullscreen; picture-in-picture" referrerpolicy="same-origin"></iframe>
</div>
<div id="teamMessages" class="teamMessages" role="log" aria-label="Mensagens da equipe"></div>
<div id="teamMediaLightbox" class="teamMediaLightbox" role="dialog" aria-modal="true" aria-label="Visualizador de mídia" hidden>
 <div class="teamMediaLightboxHead"><strong id="teamMediaLightboxTitle">Visualização</strong><button type="button" id="teamMediaLightboxClose" aria-label="Fechar visualizador">✕ Fechar</button></div>
 <div id="teamMediaLightboxBody" class="teamMediaLightboxBody"></div>
</div>
<div id="teamComposer" class="teamComposer" style="display:none" aria-label="Opções de envio e edição">
<input id="teamKind" type="hidden" value="text">
<div id="teamDeviceOptions">
  <div id="teamRoleCard" class="teamAdminCard" data-role-enrollment="__STAGE_ROLE_ENROLLMENT__" hidden>
   <strong>Nome e vínculo</strong>
   <div class="teamRemoteRow"><input id="teamRoleName" maxlength="40" placeholder="Ex.: PC da Portaria" aria-label="Nome deste aparelho"><button id="teamRoleAsk" type="button">Salvar nome</button></div>
   <div id="teamRoleStatus" role="status">Ao salvar pela primeira vez, o aparelho pede acesso no plugin.</div>
  </div>
  <div class="teamDeviceControls"><button id="teamChangeSender" type="button" class="teamChangeSender">✎ Alterar identificação</button><button id="teamPlaybackToggle" type="button" class="teamPlaybackToggle" aria-expanded="false" aria-controls="teamPlaybackInline">▶ Ativar Playback nesta PWA</button><button id="teamNoticeSwitch" type="button" class="teamNotifSwitch">🔔 Ativar avisos</button><button id="teamRemoteToggle" type="button">🎛 Controles remotos</button><button id="teamAdminToggle" type="button">⚙ Atualizações</button></div>
  <div id="teamRemoteCard" class="teamAdminCard" hidden>
    <strong>Controle remoto · Vincular aparelho</strong>
    <small>O código de controle não altera o PC Playback que reproduz o áudio. Gere um código no painel do operador ou use a autenticação administrativa abaixo.</small>
    <div class="teamRemoteRow"><input id="teamRemoteCode" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="Código de 6 dígitos" aria-label="Código de pareamento de controle remoto"><button id="teamRemotePair" type="button">Vincular controle</button></div>
    <details class="teamRemoteOperator"><summary>Sou operador: gerar código</summary><label for="teamRemoteAdmin">Token administrativo do PC (não é salvo)</label><input type="password" id="teamRemoteAdmin" autocomplete="off" placeholder="Credencial do operador"></details>
    <div class="teamRemoteRow"><button id="teamRemoteGenerate" type="button">Gerar código</button><span id="teamRemoteExpires" aria-live="polite"></span></div>
    <div id="teamRemoteStatus" role="status" aria-live="polite">Nenhum controle remoto vinculado neste navegador.</div>
    <button id="teamRemoteUnpair" type="button">Desvincular este controle</button>
  </div>
  <div id="teamAdminCard" class="teamAdminCard" hidden><strong>Atualizações do servidor Samsung</strong>
    <small>Confira a versão sem autenticar. Para instalar manualmente, entre como operador. O Samsung verifica atualizações automaticamente.</small>
    <details class="teamUpdateAuth"><summary>Sou operador · autorizar instalação</summary><label for="teamAdminKey">Credencial administrativa do PC</label>
    <input id="teamAdminKey" type="password" autocomplete="off" aria-label="Token administrativo do PC" placeholder="Token administrativo do PC">
    </details><div class="teamAdminButtons"><button id="teamUpdateCheck" type="button">Verificar versão</button><button id="teamUpdateInstall" type="button" class="teamInstallNow" disabled>Instalar atualização</button></div>
    <div id="teamAdminStatus" role="status" aria-live="polite">Informe a credencial do operador para verificar.</div>
  </div>
</div>
<div class="field teamTargetField" id="teamTargetField" style="display:none"><label for="teamSong">Vincular a</label><select id="teamSong" aria-label="Vincular playback a uma pessoa"><option value="">Sem vínculo</option></select></div>
<input type="hidden" id="teamUrl" value="">
<div class="teamComposeActions"><button id="teamCancelEdit" type="button">Fechar opções</button></div>
</div>
<div id="teamDock" class="teamDock">
<div id="teamIdentity" class="teamIdentity"><label for="teamSenderName">SEU NOME</label><input id="teamSenderName" maxlength="40" autocomplete="name" placeholder="Informe seu nome uma vez"><button id="teamIdentitySave" type="button">Salvar</button></div>


<div id="teamSelectedFile" class="teamSelectedFile" hidden><span id="teamSelectedName"></span><button id="teamFileClear" type="button" class="teamFileClear" aria-label="Remover arquivo selecionado">×</button></div>
<div class="teamQuickRow"><button id="teamAttach" class="teamAttachButton stageClipButton" data-stage-clip="idle" type="button" aria-label="Anexar foto, vídeo, áudio ou documento" title="Anexar arquivo">
<span class="stageClipSprite" aria-hidden="true">
<svg class="stageClipSvg" viewBox="0 0 120 180" xmlns="http://www.w3.org/2000/svg" focusable="false" aria-hidden="true">
  <defs>
    <linearGradient id="stageClipSilver" x1="0" y1="0" x2="1" y2=".35">
      <stop offset="0" stop-color="#68717f"/><stop offset=".22" stop-color="#f7f7fc"/><stop offset=".43" stop-color="#a4acbb"/><stop offset=".65" stop-color="#fcfcff"/><stop offset=".83" stop-color="#8c94a2"/><stop offset="1" stop-color="#dce1eb"/>
    </linearGradient>
    <radialGradient id="stageClipRim" cx=".32" cy=".2" r=".8">
      <stop offset="0" stop-color="#fff"/><stop offset=".58" stop-color="#c9d0da"/><stop offset=".84" stop-color="#69717c"/><stop offset="1" stop-color="#edf2fa"/>
    </radialGradient>
    <radialGradient id="stageClipWhite" cx=".3" cy=".25" r=".85">
      <stop offset="0" stop-color="#fff"/><stop offset=".72" stop-color="#fff"/><stop offset="1" stop-color="#cbd3df"/>
    </radialGradient>
  </defs>
  <ellipse class="stageClipShadow" cx="56" cy="169" rx="29" ry="3.2" fill="#050d1a" opacity=".35"/>
  <g class="stageClipRig">
    <path class="stageClipWire stageClipWireEdge" d="M86 98 C75 119 77 145 62 156 C47 169 28 157 27 138 C24 112 26 83 34 56 L43 27 C48 9 65 6 78 17 C91 29 84 47 80 62 L62 123 C57 140 43 141 40 128 C36 114 42 91 47 76"/>
    <path class="stageClipWire stageClipWireMetal" d="M86 98 C75 119 77 145 62 156 C47 169 28 157 27 138 C24 112 26 83 34 56 L43 27 C48 9 65 6 78 17 C91 29 84 47 80 62 L62 123 C57 140 43 141 40 128 C36 114 42 91 47 76"/>
    <path class="stageClipWire stageClipWireLight" transform="translate(-2 -1)" d="M86 98 C75 119 77 145 62 156 C47 169 28 157 27 138 C24 112 26 83 34 56 L43 27 C48 9 65 6 78 17 C91 29 84 47 80 62 L62 123 C57 140 43 141 40 128 C36 114 42 91 47 76"/>
    <path class="stageClipWire stageClipWireShade" transform="translate(2 1)" d="M86 98 C75 119 77 145 62 156 C47 169 28 157 27 138 C24 112 26 83 34 56 L43 27 C48 9 65 6 78 17 C91 29 84 47 80 62 L62 123 C57 140 43 141 40 128 C36 114 42 91 47 76"/>
    <g class="stageClipHead">
      <g class="stageClipEyeUnit" transform="translate(36 63) rotate(-10)">
        <ellipse rx="19" ry="20" fill="url(#stageClipRim)" stroke="#666f7f" stroke-width="1"/>
        <g class="stageClipEyeOpen"><ellipse rx="16.1" ry="17" fill="url(#stageClipWhite)"/>
          <g class="stageClipPupil"><ellipse rx="8.4" ry="9.3" fill="#10151c"/><ellipse cx="-2.5" cy="-3" rx="2.7" ry="2.9" fill="#fff" opacity=".93"/></g>
        </g>
        <path class="stageClipLid" d="M-15 0 Q0 4 15 0" fill="none" stroke="#6b7483" stroke-width="2.8" opacity="0"/>
      </g>
      <g class="stageClipEyeUnit" transform="translate(72 75) rotate(10)">
        <ellipse rx="19" ry="20" fill="url(#stageClipRim)" stroke="#666f7f" stroke-width="1"/>
        <g class="stageClipEyeOpen"><ellipse rx="16.1" ry="17" fill="url(#stageClipWhite)"/>
          <g class="stageClipPupil"><ellipse rx="8.4" ry="9.3" fill="#10151c"/><ellipse cx="-2.5" cy="-3" rx="2.7" ry="2.9" fill="#fff" opacity=".93"/></g>
        </g>
        <path class="stageClipLid" d="M-15 0 Q0 4 15 0" fill="none" stroke="#6b7483" stroke-width="2.8" opacity="0"/>
      </g>
      <path class="stageClipBrow stageClipBrowLeft" d="M22 40 Q32 33 45 38"/>
      <path class="stageClipBrow stageClipBrowRight" d="M61 48 Q73 44 84 55"/>
    </g>
  </g>
</svg>
</span>
<span class="stageClipOrbit" aria-hidden="true"></span><span class="stageClipBadge" aria-hidden="true"></span>
</button><textarea id="teamBody" maxlength="700" rows="1" aria-label="Mensagem ou link" placeholder="Mensagem ou link do YouTube..."></textarea><button id="teamSend" class="teamQuickSend" type="button" aria-label="Enviar mensagem ou arquivo" title="Enviar">➤</button></div>
<input type="file" id="teamFileInput" aria-label="Selecionar arquivo para compartilhar">
<button id="teamFileSend" type="button" hidden tabindex="-1" aria-hidden="true">Enviar arquivo</button>
<progress id="teamFileProgress" max="100" value="0" hidden></progress>
<div id="teamFileState" role="status" hidden></div>
<div class="teamDockOptions"><button id="teamComposeToggle" class="teamComposeToggle" type="button" aria-expanded="false">⚙ Nome e vínculo</button><span class="teamDockHint">Mensagens e links sem vínculo são permitidos</span></div>
</div></div>
<div id="messageSheet" class="sheet" style="display:none"><button type="button" class="sheetBack"><span class="handle"></span><span class="backHint">Deslize para baixo para voltar</span></button><h2>Enviar Mensagem</h2><div id="messagePresets"></div><div id="messageTemplateFields" class="templateGrid"></div><div class="field"><label>MENSAGEM</label><textarea id="messageText" maxlength="500" placeholder="Digite a mensagem"></textarea></div><div class="sendRow"><button id="sendMessage" class="bigsend">ENVIAR MENSAGEM</button><button id="strobeMessage" class="strobe" type="button" aria-pressed="false">⚡</button></div><button class="cancel" data-close="1">Voltar</button></div>
<script>
(function(){
var LOCAL_MODE=(location.protocol==='http:'&&(location.hostname==='localhost'||location.hostname==='127.0.0.1'||/^10\.|^192\.168\.|^172\.(1[6-9]|2[0-9]|3[01])\./.test(location.hostname))),PUBLIC_ORIGIN='https://adm.polegarmidiaserver.com.br',tok=LOCAL_MODE?'local':(localStorage.getItem('sc_session')||''),visitors=[],worship=[],worshipItems=[],harpaItems=[],draftVersion=0,draftBusy=false,draftTimer=null,cfg={churchName:'AD Madureira',alertPresets:[],messagePresets:[],backgroundDataUrl:'',backgroundUrl:'',backgroundBlur:5,backgroundDim:48,glassStrength:64,visualMode:'auto',localFallbackHost:'',localFallbackPort:8090,localFallbackCandidates:[]},selectedAlert='',strobe={alert:false,vehicle:true,message:false},activeSheet=null,returnFocus=null,messageTemplate='',publicFailCount=0,publicBackCount=0,pendingOps=[],worshipDraft={step:'name',name:'',hymn:'',artist:'',editIndex:-1};
function $(i){return document.getElementById(i)}
function trim(v){return String(v||'').replace(/^\s+|\s+$/g,'').replace(/\s+/g,' ')}
function esc(s){return String(s||'').replace(/[&<>\"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c]})}
function normalizeWorshipItem(x){x=x&&typeof x==='object'?x:{};return {name:trim(x.name||''),hymn:trim(x.hymn||''),artist:trim(x.artist||''),guid:trim(x.guid||''),assetTitle:trim(x.assetTitle||''),assetArtist:trim(x.assetArtist||''),found:!!x.found,setlistOk:!!x.setlistOk}}function normalizeHarpaItem(x){x=x&&typeof x==='object'?x:{};var st=String(x.status||'pending');if(['pending','current','done'].indexOf(st)<0)st='pending';return {number:trim(x.number||''),title:trim(x.title||''),hymn:trim(x.hymn||''),guid:trim(x.guid||''),status:st,found:!!x.found,addedAt:Number(x.addedAt||0)||0,playedAt:Number(x.playedAt||0)||0}}function syncWorship(){worship=worshipItems.map(function(x){return trim(x.name)}).filter(Boolean).slice(0,30)}function loadDrafts(){try{visitors=JSON.parse(localStorage.getItem('sc_public_visitors')||'[]')}catch(e){visitors=[]}try{worship=JSON.parse(localStorage.getItem('sc_public_worship')||'[]')}catch(e){worship=[]}try{worshipItems=JSON.parse(localStorage.getItem('sc_public_worship_items_r185')||'[]')}catch(e){worshipItems=[]}try{harpaItems=JSON.parse(localStorage.getItem('sc_public_harpa_items_hf3r')||'[]')}catch(e){harpaItems=[]}if(!(visitors instanceof Array))visitors=[];if(!(worship instanceof Array))worship=[];if(!(worshipItems instanceof Array))worshipItems=[];if(!(harpaItems instanceof Array))harpaItems=[];worshipItems=worshipItems.map(normalizeWorshipItem).filter(function(x){return x.name});harpaItems=harpaItems.map(normalizeHarpaItem).filter(function(x){return x.number}).slice(0,60);if(!worshipItems.length&&worship.length)worshipItems=worship.map(function(n){return normalizeWorshipItem({name:n,hymn:''})});syncWorship()}
function saveDrafts(){syncWorship();localStorage.setItem('sc_public_visitors',JSON.stringify(visitors));localStorage.setItem('sc_public_worship',JSON.stringify(worship));localStorage.setItem('sc_public_worship_items_r185',JSON.stringify(worshipItems));localStorage.setItem('sc_public_harpa_items_hf3r',JSON.stringify(harpaItems))}
function loadPendingOps(){try{pendingOps=JSON.parse(localStorage.getItem('sc_pending_ops_r184')||'[]')}catch(e){pendingOps=[]}if(!(pendingOps instanceof Array))pendingOps=[];pendingOps=pendingOps.slice(-30)}
function savePendingOps(){try{localStorage.setItem('sc_pending_ops_r184',JSON.stringify(pendingOps.slice(-30)))}catch(e){}}
function queuePending(type,data){pendingOps.push({type:type,data:data||{},ts:Date.now()});savePendingOps()}
function localCommandPath(type){return {alert:'/api/alert',vehicle:'/api/vehicle',message:'/api/message',harpa_add:'/api/harpa/add-local',visitor_list:'/api/visitor/send',worship_list:'/api/worship/send'}[type]||''}
function replayPendingLocal(){if(!LOCAL_MODE||!pendingOps.length)return;var op=pendingOps[0],u=localCommandPath(op.type);if(!u){pendingOps.shift();savePendingOps();setTimeout(replayPendingLocal,20);return}request('POST',u,op.data,false,function(ok){if(!ok)return;pendingOps.shift();savePendingOps();setTimeout(replayPendingLocal,80)})}
function adoptSharedDrafts(d){if(dragOrder)return;d=d||{};var rv=d.visitors instanceof Array?d.visitors:[],rw=d.worship instanceof Array?d.worship:[],rwi=d.worship_items instanceof Array?d.worship_items:[],rhi=d.harpa_items instanceof Array?d.harpa_items:[];visitors=rv.slice(0,40);worshipItems=rwi.map(normalizeWorshipItem).filter(function(x){return x.name}).slice(0,30);harpaItems=rhi.map(normalizeHarpaItem).filter(function(x){return x.number}).slice(0,60);if(!worshipItems.length)worshipItems=rw.slice(0,30).map(function(n){return normalizeWorshipItem({name:n,hymn:''})});syncWorship();draftVersion=Number(d.version||0)||draftVersion;saveDrafts();render()}
function request(method,url,data,auth,cb){var x=new XMLHttpRequest(),settled=false;x.open(method,url,true);x.timeout=7000;x.setRequestHeader('Cache-Control','no-cache');if(data!=null)x.setRequestHeader('Content-Type','application/json; charset=utf-8');if(auth&&tok&&!LOCAL_MODE)x.setRequestHeader('Authorization','Bearer '+tok);if(teamOwnerSecret&&url===teamEndpoint()&&!LOCAL_MODE)x.setRequestHeader('X-Stage-Device-Secret',teamOwnerSecret);function done(ok,j,status){if(settled)return;settled=true;cb(ok,j,status)}x.onreadystatechange=function(){if(x.readyState!==4)return;var j={};try{j=JSON.parse(x.responseText||'{}')}catch(e){}done(x.status>=200&&x.status<300,j,x.status)};x.ontimeout=function(){done(false,{error:'timeout'},0)};x.onerror=function(){done(false,{error:'network'},0)};try{x.send(data==null?null:JSON.stringify(data))}catch(e){done(false,{error:String(e)},0)}}
function monitorLocalToPublic(){if(!LOCAL_MODE)return;var fails=0,busy=false;setInterval(function(){if(busy)return;busy=true;var x=new XMLHttpRequest();x.open('GET','/api/meta?ping='+Date.now(),true);x.timeout=1800;x.onreadystatechange=function(){if(x.readyState!==4)return;busy=false;if(x.status>=200&&x.status<300){fails=0;return}fails++;if(fails>=2){toast('Rede local perdida. Mudando para a Internet...',false);setTimeout(function(){location.replace(PUBLIC_ORIGIN+'/?from=local')},250)}};x.ontimeout=x.onerror=function(){busy=false;fails++;if(fails>=2){setTimeout(function(){location.replace(PUBLIC_ORIGIN+'/?from=local')},250)}};try{x.send()}catch(e){busy=false;fails++}},2500)}
function pluginStateFromLocal(j){var d=j&&j.data||{};var st=d.state||(d.data&&d.data.state)||d;if(!st||typeof st!=='object')return null;return {visitors:st.draftVisitors||[],worship:st.draftWorship||[],worship_items:st.worshipItems||[],harpa_items:st.harpaItems||[],version:draftVersion}}
function pushSharedDrafts(){if(LOCAL_MODE||!tok||draftBusy)return;draftBusy=true;authApi('/api/pwa/drafts',{visitors:visitors.slice(0,40),worship:worship.slice(0,30),worship_items:worshipItems.slice(0,30),harpa_items:harpaItems.slice(0,60)},function(ok,j){draftBusy=false;if(ok&&j&&j.drafts){draftVersion=Number(j.drafts.version||draftVersion)||draftVersion}else{if(tok)setTimeout(pushSharedDrafts,1200)}})}
function scheduleDraftPush(){if(LOCAL_MODE)return;if(draftTimer)clearTimeout(draftTimer);draftTimer=setTimeout(function(){draftTimer=null;pushSharedDrafts()},120)}
function pollSharedDrafts(initial){if(!tok||draftBusy)return;if(LOCAL_MODE){request('GET','/api/state',null,false,function(ok,j){if(!ok)return;var d=pluginStateFromLocal(j);if(d)adoptSharedDrafts(d)});return}request('GET','/api/pwa/drafts',null,true,function(ok,j,code){if(code===401){logout();return}if(!ok||!j||!j.ok||!j.drafts)return;var d=j.drafts,v=Number(d.version||0)||0;if(initial&&v===0&&(visitors.length||worship.length||harpaItems.length)){pushSharedDrafts();return}if(initial||v>draftVersion)adoptSharedDrafts(d)})}
function inviteFromUrl(){try{var u=new URL(window.location.href);return String(u.searchParams.get('v')||'')}catch(e){return ''}}
function clearInviteFromUrl(){try{var u=new URL(window.location.href);u.searchParams.delete('v');var q=u.searchParams.toString();history.replaceState({},document.title,u.pathname+(q?'?'+q:'')+u.hash)}catch(e){}}
function acceptInvite(inv,done){request('POST','/api/auth/invite',{invite:inv},false,function(ok,j){if(ok&&j&&j.ok&&j.token){tok=j.token;localStorage.setItem('sc_session',tok);clearInviteFromUrl();showApp(true);loadConfig();pollSharedDrafts(true);status();if(done)done(true)}else{if(done)done(false)}})}
function bootAuth(){if(LOCAL_MODE){tok='local';showApp(true);$('logoutBtn').style.display='none';loadConfig();pollSharedDrafts(true);status();setModeLabel('LOCAL');setTimeout(replayPendingLocal,900);return}var inv=inviteFromUrl();if(inv){acceptInvite(inv,function(ok){if(!ok){showApp(false);$('loginMsg').textContent='QR inválido ou antigo. Leia novamente o QR oficial da igreja.'}});return}if(tok){request('GET','/api/status',null,true,function(ok,j,code){if(ok){showApp(true);loadConfig();pollSharedDrafts(true);setConnectionStatus(j)}else if(code===401||code===403){localStorage.removeItem('sc_session');tok='';showApp(false)}else{showApp(true);setServerStatus(false,'AGUARDANDO SERVIDOR PÚBLICO');setModeLabel('AGUARDANDO INTERNET')}})}else showApp(false)}
function toast(t,err){var b=$('toast');b.textContent=t;b.className=err?'toast err':'toast';b.style.display='block';setTimeout(function(){b.style.display='none'},3300)}
function tick(){var d=new Date();$('clock').textContent=(d.getHours()<10?'0':'')+d.getHours()+':'+(d.getMinutes()<10?'0':'')+d.getMinutes()}tick();setInterval(tick,1000)
function showApp(ok){$('loginWrap').style.display=ok?'none':'block';$('app').style.display=ok?'block':'none'}
function logout(){if(LOCAL_MODE)return;if(roleState){roleClosePlayer();teamRemoteToken='';roleApplied='';roleState=''}localStorage.removeItem('sc_session');tok='';draftVersion=0;draftBusy=false;if(draftTimer)clearTimeout(draftTimer);draftTimer=null;showApp(false);$('loginMsg').textContent=''}
function login(){var code=trim($('code').value);if(!code)return;request('POST','/api/auth/pwa',{code:code},false,function(ok,j){if(ok&&j.ok){tok=j.token;localStorage.setItem('sc_session',tok);$('code').value='';showApp(true);loadConfig();pollSharedDrafts(true);status()}else{$('loginMsg').textContent='Código inválido ou muitas tentativas.'}})}
function authApi(path,data,cb){request('POST',path,data,!LOCAL_MODE,function(ok,j,statusCode){if(!LOCAL_MODE&&statusCode===401){logout();toast('Sessão expirada. Entre novamente.',true);if(cb)cb(false,j);return}if(cb)cb(ok&&j&&j.ok!==false,j,statusCode)})}
function friendlyError(j){var e=(j&&j.error)||'erro';if(e==='pc_offline')return 'PC/S-Present desconectado. Nada foi enviado.';if(e==='delivery_failed')return 'O S-Present recusou ou não conseguiu aplicar a informação.';if(e==='delivery_timeout')return 'Não houve confirmação do S-Present a tempo.';if(e==='queue_full')return 'Fila ocupada. Aguarde e tente novamente.';return e}
function sendCommand(type,data,okmsg,done){if(LOCAL_MODE){var u=localCommandPath(type);if(!u){if(done)done(false,{error:'local_type_invalid'});return}request('POST',u,data,false,function(ok,j){if(ok&&j&&j.ok!==false){toast(okmsg||'✓ Confirmado no S-Present',false);status();if(done)done(true,j)}else{toast('Falha local: '+friendlyError(j),true);if(done)done(false,j)}});return}authApi('/api/command',{type:type,data:data},function(ok,j,statusCode){if(ok&&j&&j.confirmed){toast(okmsg||'✓ Confirmado no S-Present',false);status();if(done)done(true,j)}else if(statusCode===0){toast('Sem confirmação do servidor público. Atualize os dados antes de reenviar para evitar duplicidades.',true);setModeLabel('AGUARDANDO INTERNET');if(done)done(false,{error:'rede_publica_indisponivel'})}else{toast('Falha: '+friendlyError(j),true);if(done)done(false,j)}})}
function publishVisitors(msg){if(LOCAL_MODE)return;sendCommand('visitor_list',{names:visitors.slice()},msg||'✓ Retorno atualizado')}
function publishWorship(msg){if(LOCAL_MODE)return;syncWorship();sendCommand('worship_list',{names:worship.slice(),items:worshipItems.slice(0,30)},msg||'✓ Louvor atualizado no Retorno',function(ok){if(ok){setTimeout(function(){pollSharedDrafts(true)},650);setTimeout(function(){pollSharedDrafts(true)},1800)}})}
function worshipStepLabel(step){return step==='hymn'?'Nome do hino (obrigatório)':(step==='artist'?'Artista / intérprete (opcional)':'Nome de quem vai louvar')}
function renderWorshipProgress(){var e=$('worshipProgress');if(!e)return;var p=[];if(worshipDraft.name)p.push('<b>'+esc(worshipDraft.name)+'</b>');if(worshipDraft.hymn)p.push(esc(worshipDraft.hymn));if(worshipDraft.artist)p.push('('+esc(worshipDraft.artist)+')');var stage=worshipDraft.step==='name'?'1/3 Nome':(worshipDraft.step==='hymn'?'2/3 Hino':'3/3 Artista');e.innerHTML=(worshipDraft.editIndex>=0?'<span class="editing">EDITANDO</span> • ':'')+stage+(p.length?' • '+p.join(' › '):'')}
function loadWorshipStep(focusIt){var input=$('worshipName'),step=worshipDraft.step;input.placeholder=worshipStepLabel(step);input.maxLength=step==='name'?60:120;input.setAttribute('enterkeyhint',step==='artist'?'done':'next');input.value=step==='name'?worshipDraft.name:(step==='hymn'?worshipDraft.hymn:worshipDraft.artist);renderWorshipProgress();if(focusIt){input.focus();try{input.setSelectionRange(input.value.length,input.value.length)}catch(e){}}}
function resetWorshipFlow(focusIt){worshipDraft={step:'name',name:'',hymn:'',artist:'',editIndex:-1};loadWorshipStep(!!focusIt)}
function beginWorshipEdit(ix,item){item=normalizeWorshipItem(item||{});worshipDraft={step:'name',name:item.name,hymn:item.hymn,artist:item.artist,editIndex:ix};loadWorshipStep(true)}
function commitWorshipFlow(){var isEdit=worshipDraft.editIndex>=0,ix=worshipDraft.editIndex,payload={name:worshipDraft.name,hymn:worshipDraft.hymn,artist:worshipDraft.artist};if(!payload.name||!payload.hymn){toast('Informe nome e hino.',true);return}if(LOCAL_MODE){request('POST',isEdit?'/api/worship/edit':'/api/worship/add',isEdit?{index:ix,value:payload.name,hymn:payload.hymn,artist:payload.artist}:payload,false,function(ok){if(ok){toast(isEdit?'✓ Oportunidade corrigida':'✓ Oportunidade adicionada ao Retorno',false);resetWorshipFlow(true);pollSharedDrafts(true)}else toast(isEdit?'Falha ao corrigir.':'Falha ao adicionar.',true)});return}if(!isEdit&&worshipItems.length>=30){toast('Limite de 30 nomes.',true);return}if(isEdit){worshipItems[ix]=normalizeWorshipItem(payload)}else worshipItems.push(normalizeWorshipItem(payload));saveDrafts();render();scheduleDraftPush();publishWorship(isEdit?'✓ Oportunidade de louvor corrigida':'✓ Oportunidade adicionada ao Retorno');resetWorshipFlow(true)}
function advanceWorshipFlow(){var input=$('worshipName'),v=trim(input.value),step=worshipDraft.step;if(step==='name'){if(!v){toast('Informe o nome de quem vai louvar.',true);return}worshipDraft.name=v;worshipDraft.step='hymn';loadWorshipStep(true);return}if(step==='hymn'){if(!v){toast('Informe o nome do hino.',true);return}worshipDraft.hymn=v;worshipDraft.step='artist';loadWorshipStep(true);return}worshipDraft.artist=v;commitWorshipFlow()}
function editName(kind,ix,oldName){if(kind==='worship'){beginWorshipEdit(ix,worshipItems[ix]||normalizeWorshipItem({name:oldName,hymn:''}));return}var v=window.prompt('Corrigir nome do visitante',oldName);if(v===null)return;v=trim(v);if(!v)return;if(LOCAL_MODE){request('POST','/api/visitor/edit',{index:ix,value:v},false,function(ok){if(ok){toast('✓ Nome corrigido no Retorno',false);pollSharedDrafts(true)}else toast('Falha ao corrigir nome.',true)});return}visitors[ix]=v;saveDrafts();render();scheduleDraftPush();publishVisitors('✓ Nome corrigido no Retorno')}
function removeName(kind,ix){if(LOCAL_MODE){var u=kind==='visitor'?'/api/visitor/remove':'/api/worship/remove';request('POST',u,{index:ix},false,function(ok){if(ok){toast('✓ Retorno atualizado',false);pollSharedDrafts(true)}else toast('Falha ao remover.',true)});return}if(kind==='visitor')visitors.splice(ix,1);else worshipItems.splice(ix,1);saveDrafts();render();scheduleDraftPush();if(kind==='visitor')publishVisitors('✓ Retorno atualizado');else publishWorship('✓ Louvor atualizado no Retorno')}
var dragOrder=null;function moveLocalOrder(list,from,to){if(!Array.isArray(list)||from===to||from<0||to<0||from>=list.length||to>=list.length)return false;var x=list.splice(from,1)[0];list.splice(to,0,x);return true}function beginOrderDrag(e,kind,index,row){if(e.pointerType==='mouse'&&e.button!==0)return;e.preventDefault();dragOrder={kind:kind,from:index,row:row,pointerId:e.pointerId,parent:row.parentNode};row.classList.add('sortableDragging');document.body.classList.add('dragNoSelect');try{e.currentTarget.setPointerCapture(e.pointerId)}catch(_c){}}function moveOrderDrag(e){if(!dragOrder||dragOrder.pointerId!==e.pointerId)return;var hit=document.elementFromPoint(e.clientX,e.clientY),target=hit&&hit.closest?hit.closest('.visitor'):null;if(!target||target===dragOrder.row||target.parentNode!==dragOrder.parent)return;var r=target.getBoundingClientRect(),before=e.clientY<(r.top+r.height/2);dragOrder.parent.insertBefore(dragOrder.row,before?target:target.nextSibling);if(e.cancelable)e.preventDefault()}function finishOrderDrag(e){if(!dragOrder||dragOrder.pointerId!==e.pointerId)return;var d=dragOrder;dragOrder=null;d.row.classList.remove('sortableDragging');document.body.classList.remove('dragNoSelect');var kids=Array.prototype.filter.call(d.parent.children,function(x){return x.classList&&x.classList.contains('visitor')}),to=kids.indexOf(d.row);if(to<0||to===d.from){render();return}var list=d.kind==='worship'?worshipItems:harpaItems;if(!moveLocalOrder(list,d.from,to)){render();return}saveDrafts();render();if(LOCAL_MODE){request('POST',d.kind==='worship'?'/api/worship/reorder':'/api/harpa/reorder',{from:d.from,to:to},false,function(ok){if(ok){toast('✓ Nova ordem aplicada',false);pollSharedDrafts(true)}else{toast('Falha ao reordenar.',true);pollSharedDrafts(true)}})}else{scheduleDraftPush();toast('✓ Nova ordem salva e sincronizando',false)}}window.addEventListener('pointermove',moveOrderDrag,{passive:false});window.addEventListener('pointerup',finishOrderDrag);window.addEventListener('pointercancel',finishOrderDrag);function dragCell(kind,index,row){var c=document.createElement('div');c.className='dragCell';var b=document.createElement('button');b.type='button';b.className='dragHandle';b.textContent='⋮⋮';b.setAttribute('aria-label','Reordenar');b.onpointerdown=function(e){beginOrderDrag(e,kind,index,row)};c.appendChild(b);return c}
function renderList(boxId,items,kind){var box=$(boxId);box.innerHTML='';if(!items.length){box.innerHTML='<div style="padding:8px 3px;color:#bdc5d0;font-size:11px">Nenhum nome adicionado.</div>';return}for(var i=0;i<items.length;i++){(function(ix,n){var d=document.createElement('div');d.className='visitor';d.innerHTML='<div class="visitorname" title="Toque para editar">'+esc(n)+'</div><div class="visitorremove"><button class="x" aria-label="Remover">×</button></div>';d.querySelector('.visitorname').onclick=function(){editName(kind,ix,n)};d.querySelector('.x').onclick=function(e){if(e&&e.stopPropagation)e.stopPropagation();removeName(kind,ix)};box.appendChild(d)})(i,items[i])}}
function renderWorship(){var box=$('worshipList');box.innerHTML='';if(!worshipItems.length){box.innerHTML='<div style="padding:8px 3px;color:#bdc5d0;font-size:11px">Nenhuma oportunidade adicionada.</div>';return}worshipItems.forEach(function(item,ix){var d=document.createElement('div');d.className='visitor';d.appendChild(dragCell('worship',ix,d));var main=document.createElement('div');main.className='visitorname';main.title='Toque para editar';main.innerHTML='<b>'+esc(item.name)+'</b>'+(item.found&&item.setlistOk?'<span class="worshipCheck">✓</span>':'')+'<span class="worshipMeta">'+esc(item.hymn||'')+(item.artist?' ('+esc(item.artist)+')':'')+'</span>';main.onclick=function(){editName('worship',ix,item.name)};d.appendChild(main);var rm=document.createElement('div');rm.className='visitorremove';rm.innerHTML='<button class="x" aria-label="Remover">×</button>';rm.querySelector('.x').onclick=function(e){if(e&&e.stopPropagation)e.stopPropagation();removeName('worship',ix)};d.appendChild(rm);box.appendChild(d)})}function renderHarpa(){var box=$('harpaList');if(!box)return;box.innerHTML='';if(!harpaItems.length){box.innerHTML='<div style="padding:8px 3px;color:#bdc5d0;font-size:11px">Nenhum hino da Harpa no Retorno.</div>';return}harpaItems.forEach(function(item,ix){var d=document.createElement('div');d.className='visitor '+(item.status==='current'?'harpaCurrent':(item.status==='done'?'harpaDone':''));d.appendChild(dragCell('harpa',ix,d));var main=document.createElement('div');main.className='visitorname';main.innerHTML='<b>'+esc(item.number||'')+'</b><span class="harpaMeta">'+esc(item.hymn||item.title||'')+'</span>';d.appendChild(main);var st=document.createElement('div');st.className='visitorremove';st.style.fontSize='10px';st.style.color=item.status==='current'?'#ffb4bb':'#aab6c7';st.textContent=item.status==='current'?'PRÓXIMO':(item.status==='done'?'LIDO':'');d.appendChild(st);box.appendChild(d)})}function render(){renderList('visitorList',visitors,'visitor');renderWorship();renderHarpa()}
function addName(kind){if(kind==='worship'){advanceWorshipFlow();return}var input=$('visitorName'),name=trim(input.value);if(!name)return;if(LOCAL_MODE){request('POST','/api/visitor/add',{name:name},false,function(ok){if(ok){input.value='';input.focus();toast('✓ Nome adicionado ao Retorno',false);pollSharedDrafts(true)}else toast('Falha ao adicionar.',true)});return}if(visitors.length>=40){toast('Limite de 40 visitantes.',true);return}visitors.push(name);input.value='';saveDrafts();render();scheduleDraftPush();input.focus();publishVisitors('✓ Nome adicionado ao Retorno')}
function setModeLabel(t){var e=$('modePill');if(e)e.textContent=t}function setServerStatus(ok,label){$('serverLed').className=ok?'led ok':'led';$('serverConn').textContent=label||(ok?'SERVIDOR CONECTADO':'SERVIDOR OFFLINE')}
function setPcStatus(count,names){count=Number(count||0)||0;$('pcLed').className=count>0?'led ok':'led';$('pcConn').textContent=count<=0?'PC OFFLINE':(count===1?'1 PC CONECTADO':String(count)+' PCs CONECTADOS');$('pcConn').title=(names&&names.length)?names.join(' • '):''}
function setConnectionStatus(s){s=s||{};var count=Number(s.pc_count||0)||0;if(!count&&s.pc==='connected')count=1;setPcStatus(count,s.pc_names||((s.pc_name&&count)?[s.pc_name]:[]));setServerStatus(s.server==='online')}
function fallbackCandidates(){var out=[],seen={};function add(host,port,name){host=trim(host||'');port=Number(port||8090)||8090;if(!host||port<1||port>65535)return;var k=host+':'+port;if(seen[k])return;seen[k]=1;out.push({host:host,port:port,name:name||''})}var a=Array.isArray(cfg.localFallbackCandidates)?cfg.localFallbackCandidates:[];for(var i=0;i<a.length;i++)add(a[i]&&a[i].host,a[i]&&a[i].port,a[i]&&a[i].name);add(cfg.localFallbackHost,cfg.localFallbackPort,'');if(!out.length)add(localStorage.getItem('sc_local_fallback'),localStorage.getItem('sc_local_fallback_port'),'');return out}function tryLocalFallback(){if(!LOCAL_MODE){setModeLabel('AGUARDANDO SERVIDOR PÚBLICO');toast('A conexão pública está instável. A PWA permanecerá no servidor na Internet.',true)}}
function status(){if(!tok)return;if(LOCAL_MODE){request('GET','/api/meta',null,false,function(ok,m){if(ok){setPcStatus(m.spresenterConnected?1:0,m.remotePcName?[m.remotePcName]:[]);setServerStatus(!!m.spresenterConnected,'MODO LOCAL — '+(m.spresenterConnected?'S-PRESENT CONECTADO':'S-PRESENT OFFLINE'));setModeLabel('LOCAL');}else{setPcStatus(0,[]);setServerStatus(false,'MODO LOCAL OFFLINE')}});return}request('GET','/api/status',null,true,function(ok,s,code){if(code===401){logout();return}if(ok){publicFailCount=0;setConnectionStatus(s);setModeLabel('INTERNET')}else{publicFailCount++;setServerStatus(false);setPcStatus(0,[]);if(publicFailCount>=3)setModeLabel('AGUARDANDO SERVIDOR PÚBLICO')}})}
function probePublicReturn(){if(!LOCAL_MODE||!(new URL(location.href)).searchParams.get('fallback'))return;try{fetch(PUBLIC_ORIGIN+'/health?ts='+Date.now(),{cache:'no-store'}).then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.json()}).then(function(j){if(!j||!j.ok)throw new Error('health');publicBackCount++;if(publicBackCount>=2){setServerStatus(true,'INTERNET RESTAURADA — VOLTANDO');setModeLabel('RETORNANDO');setTimeout(function(){location.replace(PUBLIC_ORIGIN)},700)}}).catch(function(){publicBackCount=0})}catch(e){publicBackCount=0}}
function syncTeamGlassWall(){
 var sheet=$('teamSheet'),wall=document.querySelector('.bg');
 if(!sheet||!wall)return;
 var img=window.getComputedStyle(wall).backgroundImage;
 if(img&&img!=='none'){
  sheet.style.setProperty('--team-glass-wall',img);
  sheet.classList.add('teamGlassWall');
 }else{
  sheet.style.removeProperty('--team-glass-wall');
  sheet.classList.remove('teamGlassWall');
 }
}
function applyAppearance(){var bg=$('app')&&document.querySelector('.bg'),shade=document.querySelector('.shade');$('churchName').textContent=cfg.churchName||'AD Madureira';if(bg){var bgsrc=cfg.backgroundUrl||cfg.backgroundDataUrl||'';if(bgsrc)bg.style.backgroundImage='url('+JSON.stringify(bgsrc)+')';else bg.style.backgroundImage='linear-gradient(145deg,#31425c,#10151d)';var blur=Math.max(0,Math.min(18,Number(cfg.backgroundBlur||0)));bg.style.filter='blur('+blur+'px) grayscale(.20) brightness(.72)';bg.style.webkitFilter=bg.style.filter}if(shade){var dim=Math.max(0,Math.min(85,Number(cfg.backgroundDim==null?48:cfg.backgroundDim)))/100;shade.style.background='rgba(18,22,28,'+dim+')'}var gs=Math.max(25,Math.min(90,Number(cfg.glassStrength==null?64:cfg.glassStrength)))/100;document.documentElement.style.setProperty('--glass-alpha',String(gs));document.body.className=(cfg.visualMode==='compat'?'compat':'');if(activeSheet===$('teamSheet'))syncTeamGlassWall()}
function loadConfig(){var u=LOCAL_MODE?'/api/config':'/api/pwa/config';request('GET',u,null,!LOCAL_MODE,function(ok,j,code){if(!LOCAL_MODE&&code===401){logout();return}if(!ok)return;var c=LOCAL_MODE?((j.data&&j.data.config)||(j.data&&j.data.data&&j.data.data.config)||j.config):j.config;if(c){cfg=c||cfg;var fc=fallbackCandidates();if(fc.length){localStorage.setItem('sc_local_fallback',fc[0].host);localStorage.setItem('sc_local_fallback_port',String(fc[0].port))}else{localStorage.removeItem('sc_local_fallback');localStorage.removeItem('sc_local_fallback_port')}applyAppearance();renderPresets()}})}
function templateTokens(t){var out=[],seen={},re=/\{([^{}]{1,30})\}/g,m;while((m=re.exec(String(t||'')))){var k=trim(m[1]);if(k&&!seen[k]){seen[k]=1;out.push(k)}}return out}
function updateMessageTemplate(){var box=$('messageTemplateFields'),vals={};if(!messageTemplate)return;var ins=box.querySelectorAll('input[data-token]');for(var i=0;i<ins.length;i++)vals[ins[i].getAttribute('data-token')]=trim(ins[i].value);$('messageText').value=messageTemplate.replace(/\{([^{}]{1,30})\}/g,function(_,k){k=trim(k);return vals[k]||'{'+k+'}'})}
function chooseMessageTemplate(t){var box=$('messageTemplateFields');if(messageTemplate===t){messageTemplate='';box.innerHTML='';$('messageText').value='';return false}messageTemplate=t||'';box.innerHTML='';var tokens=templateTokens(t),isHarpa=/harpa\s+crist[aã]/i.test(messageTemplate);if(!tokens.length){$('messageText').value=t;return true}for(var i=0;i<tokens.length;i++){var k=tokens[i],w=document.createElement('div');w.className='templateItem';var l=document.createElement('label');l.textContent=/^\d+$/.test(k)?('VALOR '+k):k.toUpperCase();var inp=document.createElement('input');inp.setAttribute('data-token',k);inp.placeholder=k;if(isHarpa&&/^\d+$/.test(k)){inp.setAttribute('inputmode','numeric');inp.setAttribute('pattern','[0-9]*');inp.setAttribute('data-numeric','1');inp.setAttribute('autocomplete','off')}inp.oninput=function(){if(this.getAttribute('data-numeric')==='1')this.value=this.value.replace(/\D+/g,'');updateMessageTemplate()};w.appendChild(l);w.appendChild(inp);box.appendChild(w)}updateMessageTemplate();var f=box.querySelector('input');if(f)f.focus();return true}
function renderPresets(){var a=$('alertPresets');a.innerHTML='';for(var i=0;i<(cfg.alertPresets||[]).length;i++){(function(t){var b=document.createElement('button');b.type='button';b.className='preset';b.textContent=t;b.onclick=function(){selectedAlert=t;$('customAlert').value='';var all=a.getElementsByTagName('button');for(var k=0;k<all.length;k++)all[k].className='preset';b.className='preset selected'};a.appendChild(b)})(cfg.alertPresets[i])}var m=$('messagePresets');m.innerHTML='';for(var j=0;j<(cfg.messagePresets||[]).length;j++){(function(t){var b=document.createElement('button');b.type='button';b.className='shortcut';b.textContent=t;b.onclick=function(){var selected=chooseMessageTemplate(t);var all=m.getElementsByTagName('button');for(var k=0;k<all.length;k++)all[k].className='shortcut';if(selected)b.className='shortcut selected'};m.appendChild(b)})(cfg.messagePresets[j])}}
function openSheet(id){var next=$(id);if(activeSheet===next){closeSheets();return false}if(activeSheet){activeSheet.style.display='none';activeSheet.style.transform='translateX(-50%)'}returnFocus=document.activeElement;activeSheet=next;document.body.style.overflow='hidden';$('sheetShade').style.display='block';activeSheet.style.display=id==='teamSheet'?'flex':'block';if(stageClipAnimator)stageClipAnimator.sync();return true}
function closeSheets(){if(activeSheet===$('teamSheet')){teamMediaClose();var playing=$('teamMessages').querySelectorAll('audio,video');for(var ix=0;ix<playing.length;ix++){try{playing[ix].pause()}catch(e){}}teamMediaCleanup()}if(activeSheet&&activeSheet.contains(document.activeElement))document.activeElement.blur();document.body.style.overflow='';$('sheetShade').style.display='none';['alertSheet','vehicleSheet','harpaSheet','messageSheet','teamSheet'].forEach(function(id){$(id).style.display='none';$(id).style.transform='translateX(-50%)'});activeSheet=null;if(stageClipAnimator)stageClipAnimator.sync();if(returnFocus&&returnFocus.focus)returnFocus.focus();returnFocus=null}
function enableSwipe(sheet,handleOnly){var start=null,dragging=false,lastY=0,back=sheet.querySelector('.sheetBack');
back.onclick=handleOnly?function(e){e.preventDefault();if(sheet.id==='harpaSheet')closeSheets()}:closeSheets;
function reset(){start=null;dragging=false;lastY=0;sheet.style.transform='translateX(-50%)'}
function begin(x,y,target){reset();if(handleOnly){if(!back.contains(target))return}else if(!back.contains(target)&&sheet.scrollTop>0)return;start={x:x,y:y}}
function move(x,y,e){if(!start)return;var dx=x-start.x,dy=y-start.y;if(!dragging&&(Math.abs(dx)>12&&Math.abs(dx)>Math.abs(dy)||dy<-10)){reset();return}if(dy>10&&dy>Math.abs(dx)*1.4)dragging=true;if(dragging){if(e.cancelable)e.preventDefault();lastY=Math.max(0,dy);sheet.style.transform='translateX(-50%) translateY('+Math.min(lastY,180)+'px)'}}
function end(){var dismiss=dragging&&lastY>=72;reset();if(dismiss)closeSheets()}
sheet.addEventListener('touchstart',function(e){if(e.touches.length!==1){reset();return}var t=e.touches[0];begin(t.clientX,t.clientY,e.target)},{passive:true});
sheet.addEventListener('touchmove',function(e){if(e.touches.length!==1){reset();return}var t=e.touches[0];move(t.clientX,t.clientY,e)},{passive:false});
sheet.addEventListener('touchend',end,false);sheet.addEventListener('touchcancel',reset,false);
if(handleOnly){var mouseDown=false;
back.addEventListener('mousedown',function(e){if(e.button!==0)return;mouseDown=true;begin(e.clientX,e.clientY,e.target);e.preventDefault()},false);
window.addEventListener('mousemove',function(e){if(mouseDown)move(e.clientX,e.clientY,e)},false);
window.addEventListener('mouseup',function(){if(mouseDown){mouseDown=false;end()}},false);
}
}
function setStrobe(kind,id){var b=$(id);function paint(){b.className='strobe'+(strobe[kind]?' active':'');b.setAttribute('aria-pressed',String(!!strobe[kind]))}b.onclick=function(){strobe[kind]=!strobe[kind];paint()};paint()}
$('loginBtn').onclick=login;$('code').onkeydown=function(e){e=e||window.event;if((e.keyCode||e.which)===13)login()};$('logoutBtn').onclick=logout;
$('addVisitor').onclick=function(){addName('visitor')};$('visitorName').onkeydown=function(e){e=e||window.event;if((e.keyCode||e.which)===13)addName('visitor')};
$('addWorship').onclick=function(){addName('worship')};$('worshipName').onkeydown=function(e){e=e||window.event;var k=e.keyCode||e.which;if(k===13){e.preventDefault&&e.preventDefault();advanceWorshipFlow()}else if(k===27){e.preventDefault&&e.preventDefault();resetWorshipFlow(true)}};
$('openAlert').onclick=function(){openSheet('alertSheet')};$('openVehicle').onclick=function(){openSheet('vehicleSheet')};$('openHarpa').onclick=function(){openSheet('harpaSheet');$('harpaNumber').focus()};$('sheetShade').onclick=function(){if(activeSheet!==$('teamSheet'))closeSheets()};var cs=document.querySelectorAll('[data-close]');for(var ci=0;ci<cs.length;ci++)cs[ci].onclick=closeSheets;['alertSheet','vehicleSheet','messageSheet'].forEach(function(id){enableSwipe($(id))});enableSwipe($('harpaSheet'),true);
// HF3S-HF2: adicionar hino pelo numero, sem exigir mensagem com variaveis.
function addHarpaNumber(){var number=trim($('harpaNumber').value);if(!/^\d{1,4}$/.test(number)||Number(number)<1){toast('Digite somente o numero do hino (ex.: 412).',true);return;}
  var n=String(parseInt(number,10));
  if(harpaItems.some(function(x){return String(parseInt(x.number||0,10))===n;})){toast('Este hino ja esta na fila.',true);return;}
  $('addHarpaNumber').disabled=true;
  sendCommand('harpa_add',{numbers:[n]},'✓ Hino '+n+' enviado ao Spresenter',function(ok){$('addHarpaNumber').disabled=false;if(ok){$('harpaNumber').value='';pollSharedDrafts(true);$('harpaNumber').focus();}});
}
$('addHarpaNumber').onclick=addHarpaNumber;
$('harpaNumber').addEventListener('keydown',function(e){if(e.key==='Enter'){e.preventDefault();addHarpaNumber();}});
$('customAlert').oninput=function(){if(trim(this.value))selectedAlert=''};$('sendCustomAlert').onclick=function(){var t=trim($('customAlert').value)||selectedAlert;if(!t){toast('Selecione ou digite um alerta.',true);return}sendCommand('alert',{text:t,flash:strobe.alert},'✓ Alerta confirmado no S-Present',function(ok){if(ok){selectedAlert='';$('customAlert').value='';closeSheets()}})};
$('sendVehicle').onclick=function(){var plate=trim($('plate').value);if(!plate){toast('Informe a placa.',true);return}sendCommand('vehicle',{plate:plate,model:trim($('model').value),color:trim($('color').value),problem:trim($('problem').value),flash:strobe.vehicle},'✓ Veículo confirmado no S-Present',function(ok){if(ok)closeSheets()})};
$('sendMessage').onclick=function(){var t=trim($('messageText').value);if(!t){toast('Digite a mensagem.',true);return}if(/\{[^{}]+\}/.test(t)){toast('Preencha os campos variáveis da mensagem.',true);return}sendCommand('message',{text:t,flash:strobe.message},'✓ Mensagem confirmada no S-Present',function(ok){if(ok){messageTemplate='';$('messageTemplateFields').innerHTML='';$('messageText').value='';closeSheets()}})};

// HF3T: chat separado dos avisos; falha nunca dispara comando de palco.
function teamVideoId(raw){
 try{var u=new URL(String(raw||''));if(u.protocol!=='https:')return '';
 var h=u.hostname.toLowerCase().replace(/^www\./,'').replace(/^m\./,'');var id='';
 if(h==='youtu.be'){id=u.pathname.split('/')[1]||'';}
 else if(h==='youtube.com'||h==='music.youtube.com'||h==='youtube-nocookie.com'){
   var parts=u.pathname.split('/');id=(parts[1]==='shorts'||parts[1]==='live'||parts[1]==='embed')?(parts[2]||''):(u.searchParams.get('v')||'');
 }
 return /^[a-zA-Z0-9_-]{11}$/.test(id)?id:'';
 }catch(e){return ''}
}
function teamAppendLink(parent,m){
 if(!m.url)return;var video=teamVideoId(m.url);var link=document.createElement('a');link.href=m.url;link.target='_blank';link.rel='noopener noreferrer';
 if(!video){link.textContent=m.url;parent.appendChild(link);return}
 var card=document.createElement('div');card.className='teamYoutubeCard';
 var thumb=document.createElement('img');thumb.src='https://i.ytimg.com/vi/'+video+'/hqdefault.jpg';thumb.alt='Miniatura do vídeo do YouTube';thumb.loading='lazy';thumb.referrerPolicy='no-referrer';
 var desc=document.createElement('span');desc.className='teamYoutubeDesc';
 var badge=document.createElement('strong');badge.textContent='▶ YouTube · '+(m.kind==='playback'?'Playback':'Link');
 var title=document.createElement('span');title.textContent=(m.target&&m.target.hymn?m.target.hymn:(m.body||'Abrir vídeo no YouTube'));
 var action=document.createElement('small');action.textContent='Abrir no navegador';
 desc.appendChild(badge);desc.appendChild(title);desc.appendChild(action);
 link.className='teamYoutubeLink';link.setAttribute('aria-label','Abrir vídeo do YouTube');link.appendChild(thumb);link.appendChild(desc);card.appendChild(link);parent.appendChild(card)
}

var teamData={revision:-1,messages:[],songs:[],playbacks:{},file_remote_max_bytes:0,file_local_max_bytes:0},teamBusy=false,teamEditId='',teamEditRev=0,teamPendingShare=null,teamMediaUrls=[],teamMediaGeneration=0,teamThumbObserver=null,teamUploading=false,teamSharedFile=null,teamAssociationOnly=false;
var teamSenderSaved='';
try{teamSenderSaved=trim(localStorage.getItem('sc_team_sender_name')||'').slice(0,40)}catch(e){}
$('teamSenderName').value=teamSenderSaved;
function teamIdentityRender(){$('teamIdentity').hidden=!!teamSenderSaved;$('teamChangeSender').textContent=teamSenderSaved?'✎ Alterar identificação':'✎ Informar identificação'}
function teamIdentityCommit(){var value=trim($('teamSenderName').value).slice(0,40);
 if(!value){teamInfo('Informe o nome para identificar suas mensagens.',true);$('teamSenderName').focus();return false}
 teamSenderSaved=value;try{localStorage.setItem('sc_team_sender_name',value)}catch(e){}
 $('teamSenderName').value=value;teamIdentityRender();teamInfo('✓ Nome salvo neste aparelho.',false);return true}
function teamSenderForSend(){var v=trim($('teamSenderName').value).slice(0,40);if(v&&v!==teamSenderSaved)teamIdentityCommit();return teamSenderSaved}
$('teamIdentitySave').onclick=teamIdentityCommit;
$('teamSenderName').addEventListener('keydown',function(e){if(e.key==='Enter'){e.preventDefault();teamIdentityCommit()}});
$('teamChangeSender').onclick=function(){$('teamIdentity').hidden=false;teamComposerOpen(true);$('teamSenderName').focus();$('teamSenderName').select()};
teamIdentityRender();
// HF6: pareamento e player na propria PWA, perto das opcoes de identificacao.
// A ativacao e deliberada; a PWA da recepcao continua somente registrando links.
var teamPlaybackActive=false;
var teamPlaybackKey='sc_team_playback_enabled_hf8';
function teamPlaybackAuthorized(){try{return !LOCAL_MODE&&!!localStorage.getItem('sc_playback_token')}catch(e){return false}}
function teamPlaybackSet(active){
 var area=$('teamPlaybackInline'),frame=$('teamPlaybackFrame'),btn=$('teamPlaybackToggle');
 if(!area||!frame||!btn)return;
 if(active){
   if(!teamPlaybackActive){area.hidden=false;area.setAttribute('data-media',teamPlaybackAuthorized()?'idle':'pair');frame.setAttribute('src','/playback?embedded=1');}
   teamPlaybackActive=true;area.hidden=false;btn.setAttribute('aria-expanded','true');
   btn.textContent='■ Desativar Playback nesta PWA';teamComposerOpen(false);
   try{localStorage.setItem(teamPlaybackKey,'1')}catch(e){}
 }else{
   var closePanel=function(){teamPlaybackActive=false;frame.setAttribute('src','about:blank');area.hidden=true;
    try{localStorage.removeItem(teamPlaybackKey);localStorage.removeItem('sc_playback_token')}catch(e){}
    btn.setAttribute('aria-expanded','false');btn.textContent='▶ Ativar Playback nesta PWA';
    if(teamData){teamData.revision=-1;teamLoad()}
   };
   if(!teamPlaybackActive||btn.disabled)return;
   if(teamPlaybackAuthorized()){
    if(!window.confirm('Desativar o receptor Playback neste dispositivo? Será necessário um novo código para vinculá-lo.'))return;
    btn.disabled=true;
    var x=new XMLHttpRequest();x.open('POST','/api/playback/local-deactivate',true);x.timeout=3500;
    x.setRequestHeader('X-Playback-Token',localStorage.getItem('sc_playback_token'));
    x.onload=function(){btn.disabled=false;if(x.status===200||x.status===401){closePanel();return}teamInfo('Não foi possível confirmar a desativação do receptor.',true)};
    x.onerror=x.ontimeout=function(){btn.disabled=false;teamInfo('Sem confirmação de desativação. Verifique a conexão e tente novamente.',true)};
    x.send();
   }else closePanel();
 }
}
$('teamPlaybackToggle').onclick=function(){
 if(roleState==='principal'||roleState==='reserva'){
  if(teamPlaybackActive){teamInfo('Para retirar este receptor, altere o acesso no cartão do plugin.',false);return}
  roleStartPlayer();return
 }
 if(roleState){roleBox.scrollIntoView({block:'nearest'});return}
 teamPlaybackSet(!teamPlaybackActive)
};
// HF12: Admin gate: PC token is held in memory only and never saved to localStorage.
var teamUpdateAvailable=false,teamAdminBusy=false,teamUpdateLatest=null,teamAdminTimer=null;
function teamAdminRequest(method,url,data,cb){
 var token=String($('teamAdminKey').value||'').trim();if(!token){cb(false,{error:'credencial_necessaria'});return}
 var x=new XMLHttpRequest();x.open(method,url,true);x.timeout=12000;x.setRequestHeader('X-PC-Token',token);
 x.setRequestHeader('Cache-Control','no-store');if(data)x.setRequestHeader('Content-Type','application/json');
 x.onload=function(){var j={};try{j=JSON.parse(x.responseText||'{}')}catch(e){}cb(x.status>=200&&x.status<300&&j.ok,j)};
 x.onerror=x.ontimeout=function(){cb(false,{error:'Falha de rede'})};x.send(data?JSON.stringify(data):null);
}
function teamAdminDisplay(d){
 teamUpdateLatest=d;teamUpdateAvailable=!!(d&&d.update_available&&d.installer_ready);
 var inst=d&&d.installed_version||'indeterminada',avail=d&&d.available_version||'não consultada',text='Instalada: '+inst+'\nGitHub: '+avail;
 if(d&&d.running)text+='\nInstalação em andamento — confira o resultado após reconexão.';
 if(d&&d.error)text+='\n'+d.error;
 if(d&&d.last_log)text+='\nÚltimo evento: '+d.last_log;
 $('teamAdminStatus').textContent=text;
 $('teamUpdateInstall').disabled=!(teamUpdateAvailable&&!teamAdminBusy&&!(d&&d.running));
}
function teamAdminCheck(){if(teamAdminBusy)return;teamAdminBusy=true;$('teamUpdateCheck').disabled=true;
 var x=new XMLHttpRequest();x.open('GET','/api/updates/version',true);x.timeout=8500;
 x.onload=function(){teamAdminBusy=false;$('teamUpdateCheck').disabled=false;var d={};try{d=JSON.parse(x.responseText)}catch(e){}
  if(x.status===200&&d.ok)teamAdminDisplay(d);else $('teamAdminStatus').textContent='Não foi possível consultar o Samsung.'};
 x.onerror=x.ontimeout=function(){teamAdminBusy=false;$('teamUpdateCheck').disabled=false;$('teamAdminStatus').textContent='Sem conexão com o Samsung.'};x.send();
}
function teamAdminReadCached(){teamAdminCheck()}

$('teamAdminToggle').onclick=function(){var card=$('teamAdminCard');card.hidden=!card.hidden;$('teamRemoteCard').hidden=true;this.setAttribute('aria-expanded',card.hidden?'false':'true');
 if(card.hidden){$('teamAdminKey').value='';$('teamUpdateInstall').disabled=true;teamUpdateAvailable=false;if(teamAdminTimer){clearInterval(teamAdminTimer);teamAdminTimer=null}}
 else{teamAdminCheck();teamAdminTimer=setInterval(function(){if(!$('teamAdminCard').hidden)teamAdminCheck()},30000)}
};
$('teamUpdateCheck').onclick=teamAdminCheck;
$('teamUpdateInstall').onclick=function(){
 if(!teamUpdateAvailable||teamAdminBusy)return;
 if(!String($('teamAdminKey').value||'').trim()){document.querySelector('#teamSheet .teamUpdateAuth').open=true;$('teamAdminKey').focus();$('teamAdminStatus').textContent='Informe a credencial do operador para instalar.';return}
 if(!window.confirm('Instalar agora '+(teamUpdateLatest&&teamUpdateLatest.available_version||'a nova versão')+' no Samsung? O servidor será reiniciado e a PWA ficará temporariamente indisponível. Backup automático será criado.'))return;
 teamAdminBusy=true;$('teamUpdateInstall').disabled=true;
 teamAdminRequest('POST','/api/admin/install-update',{confirm:'INSTALL_STAGE_UPDATE',expected_version:teamUpdateLatest.available_version},function(ok,d){teamAdminBusy=false;
  $('teamAdminStatus').textContent=ok?'Instalação aceita. Download, backup e reinício em andamento. O status será atualizado após reconexão.':'Falha: '+(d.error||'sem resposta');
  setTimeout(teamAdminCheck,8000);
 });
};

window.addEventListener('message',function(ev){
 var frame=$('teamPlaybackFrame'),area=$('teamPlaybackInline');
 if(!frame||!area||ev.origin!==location.origin||ev.source!==frame.contentWindow)return;
 var data=ev.data;
 if(!data||data.stageCompanionPlaybackLayout!==1)return;
 var mode=String(data.mode||'idle');
 if(['idle','audio','video','pair','unlock'].indexOf(mode)<0)return;
 area.setAttribute('data-media',mode);
 var statusLabel=$('teamPlaybackStatusLabel');
 if(statusLabel){statusLabel.textContent=mode==='pair'?'● PC Playback · Pareamento necessário':
  (mode==='video'?'● PC Playback · Player YouTube':
  (mode==='audio'?'● PC Playback · Áudio ativo':(mode==='unlock'?'● PC Playback · Autorizar reprodução':'● PC Playback · Conectado')));}
 if(teamData){teamData.revision=-1;teamLoad()}
});
function teamEndpoint(){return LOCAL_MODE?'/api/team/chat':'/api/pwa/team-chat'}
var teamOwnerSecret='';try{teamOwnerSecret=localStorage.getItem('sc_team_owner_secret_hf9')||'';if(!/^[a-f0-9]{64}$/.test(teamOwnerSecret)&&window.crypto&&crypto.getRandomValues){var raw=new Uint8Array(32);crypto.getRandomValues(raw);teamOwnerSecret=Array.prototype.map.call(raw,function(v){return ('0'+v.toString(16)).slice(-2)}).join('');localStorage.setItem('sc_team_owner_secret_hf9',teamOwnerSecret)}}catch(e){teamOwnerSecret=''}
function teamInfo(t,err){var x=$('teamStatus');if(x){x.textContent=t;x.style.color=err?'#ffb6c4':'#abf0c7';x.setAttribute('data-error',err?'true':'false');x.setAttribute('data-sync',err?'error':(t.indexOf('Sincronizado')===0?'ok':(t.indexOf('Sincronizando')===0?'busy':'info')))}}
function teamFileSize(n){n=Number(n||0);return n<1048576?Math.ceil(n/1024)+' KB':(n/1048576).toFixed(1)+' MB'}
function teamFileDownload(m){if(!m||!m.file)return;
 if(!LOCAL_MODE&&m.file.available_remote===false){
  var msg='Arquivo disponível apenas no PC da rede local. O servidor público não possui uma cópia para baixar. Abra a PWA local do PC que armazenou o arquivo.';
  teamInfo(msg,true);toast(msg,true);return;
 }
 var sha=String(m.file.sha256||'');if(!/^[a-f0-9]{64}$/.test(sha))return;
 var endpoint=LOCAL_MODE?'/api/team/files/'+sha:'/api/pwa/team-files/'+sha;
 var xhr=new XMLHttpRequest();xhr.open('GET',endpoint,true);xhr.responseType='blob';xhr.timeout=Math.max(90000,Math.min(86400000,Math.ceil(Number(m.file.size||0)/131072)*1000));
 if(!LOCAL_MODE&&tok)xhr.setRequestHeader('Authorization','Bearer '+tok);
 teamInfo('Baixando '+String(m.file.name||'arquivo')+'…',false);
 xhr.onprogress=function(e){if(e.lengthComputable)teamInfo('Baixando '+Math.round(e.loaded*100/e.total)+'%…',false)};
 xhr.onload=function(){if(xhr.status!==200){teamInfo(xhr.status===410?'Arquivo temporário expirou no Samsung. Consulte o PC na rede local.':'Download indisponível ('+xhr.status+').',true);return}
  var blob=xhr.response,url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=String(m.file.name||'arquivo');document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(url)},30000);teamInfo('Arquivo pronto para salvar.',false)};
 xhr.onerror=xhr.ontimeout=function(){teamInfo('Falha de rede no download.',true)};xhr.send();
}
function teamFileUpload(){var input=$('teamFileInput'),file=teamSharedFile||(input&&input.files&&input.files[0]);if(!file){teamInfo('Escolha um arquivo.',true);stageClipState('error');return}
 var max=LOCAL_MODE?Number(teamData.file_local_max_bytes||0):Number(teamData.file_remote_max_bytes||0);if(!LOCAL_MODE&&max<=0){teamInfo('Aguardando capacidade do servidor. Aguarde sincronizar o chat e tente novamente.',true);teamLoad();stageClipState('error');return}if(file.size<1||(max>0&&file.size>max)){teamInfo('Capacidade disponível: '+(max>0?teamFileSize(max):'a consultar')+'. Atualize o chat e tente novamente.',true);stageClipState('error');return}
 var button=$('teamSend'),attach=$('teamAttach'),progress=$('teamFileProgress'),state=$('teamFileState');
 teamUploading=true;stageClipState('sending');button.disabled=true;attach.disabled=true;progress.hidden=false;progress.value=0;state.hidden=false;state.textContent='Enviando '+file.name+'…';
 function finish(msg,error){teamUploading=false;button.disabled=false;attach.disabled=false;progress.hidden=true;state.hidden=true;state.textContent='';teamInfo(msg,!!error);stageClipState(error?'error':'success');if(!error){input.value='';teamSharedFile=null;teamSelectedUpdate();teamData.revision=-1;teamLoad()}else{teamSelectedUpdate()}}
 function success(j){if(j.message&&j.message.id){teamNotifyIds.push(j.message.id);teamNotifyIds=teamNotifyIds.slice(-200);teamNoticeReady=true;teamNoticeSave()}finish(j.pending?'Arquivo salvo no PC; aguardando sincronização do chat.':'✓ Arquivo recebido e publicado.',false)}
 function headers(xhr){xhr.setRequestHeader('Content-Type','application/octet-stream');xhr.setRequestHeader('X-Stage-File-Name',encodeURIComponent(file.name));xhr.setRequestHeader('X-Stage-File-Type',file.type||'application/octet-stream');xhr.setRequestHeader('X-Stage-Sender-Name',encodeURIComponent(teamSenderForSend()));if(!LOCAL_MODE&&tok)xhr.setRequestHeader('Authorization','Bearer '+tok)}
 if(LOCAL_MODE){
  var direct=new XMLHttpRequest();direct.open('POST','/api/team/files/upload',true);direct.timeout=Math.max(120000,Math.min(86400000,Math.ceil(file.size/131072)*1000));headers(direct);
  direct.upload.onprogress=function(e){if(e.lengthComputable){progress.value=Math.round(e.loaded*100/e.total);state.textContent='Enviando '+progress.value+'% de '+teamFileSize(file.size)}};
  direct.onload=function(){var j={};try{j=JSON.parse(direct.responseText||'{}')}catch(e){}if(direct.status>=200&&direct.status<300&&j.ok)success(j);else finish('Falha ao enviar: '+String(j.error||direct.status),true)};
  direct.onerror=direct.ontimeout=function(){finish('Falha no envio local. Confira o chat antes de reenviar.',true)};
  direct.send(file);return
 }
 // Rede externa: blocos de 512 KiB evitam HTTP 413 do Nginx legado (limite padrao de 1 MiB).
 var bytes=new Uint8Array(16),i;crypto.getRandomValues(bytes);var uploadId=Array.prototype.map.call(bytes,function(b){return ('0'+b.toString(16)).slice(-2)}).join('');
 var chunkSize=512*1024,total=Math.ceil(file.size/chunkSize),index=0,retry=0;
 function sendNext(){if(index>=total){finish('Envio completo, mas sem confirmação final.',true);return}
  var start=index*chunkSize,end=Math.min(start+chunkSize,file.size),xhr=new XMLHttpRequest();
  xhr.open('POST','/api/pwa/team-files/chunk',true);xhr.timeout=45000;headers(xhr);
  xhr.setRequestHeader('X-Stage-Upload-ID',uploadId);xhr.setRequestHeader('X-Stage-Chunk-Index',String(index));xhr.setRequestHeader('X-Stage-Chunk-Count',String(total));xhr.setRequestHeader('X-Stage-File-Size',String(file.size));
  xhr.upload.onprogress=function(e){if(e.lengthComputable){progress.value=Math.min(100,Math.round((start+e.loaded)*100/file.size));state.textContent='Enviando '+progress.value+'% · parte '+(index+1)+'/'+total}};
  function problem(j,code){if(retry<2&&(code===0||code===429||code>=500)){retry++;state.textContent='Reconectando… tentativa '+retry+'/2';setTimeout(sendNext,800*retry);return}
   finish('Falha no envio: '+String(j.error||code)+'. Verifique a rede e tente novamente.',true)}
  xhr.onload=function(){var j={};try{j=JSON.parse(xhr.responseText||'{}')}catch(e){}if(xhr.status>=200&&xhr.status<300&&j.ok){progress.value=Math.round(end*100/file.size);if(index===total-1){if(j.pending_chunks)problem({error:'assembly_missing'},409);else success(j)}else{index++;retry=0;sendNext()}}else problem(j,xhr.status)};
  xhr.onerror=xhr.ontimeout=function(){problem({error:'network'},0)};
  xhr.send(file.slice(start,end));
 }
 sendNext()
}
function teamMediaCleanup(){
 teamMediaGeneration++;
 if(teamThumbObserver){teamThumbObserver.disconnect();teamThumbObserver=null;}
 for(var k=0;k<teamMediaUrls.length;k++){try{URL.revokeObjectURL(teamMediaUrls[k])}catch(e){}}
 teamMediaUrls=[];
}
function teamMediaFetch(m,done){
 if(!m||!m.file||(!LOCAL_MODE&&m.file.available_remote===false)){done(null,'Arquivo não disponível no Samsung.');return}
 var sha=String(m.file.sha256||'');if(!/^[a-f0-9]{64}$/.test(sha)){done(null,'Identificador inválido.');return}
 var xhr=new XMLHttpRequest();xhr.open('GET',(LOCAL_MODE?'/api/team/files/':'/api/pwa/team-files/')+sha,true);
 xhr.responseType='blob';xhr.timeout=120000;
 if(!LOCAL_MODE&&tok)xhr.setRequestHeader('Authorization','Bearer '+tok);
 xhr.onload=function(){if(xhr.status!==200||!xhr.response){done(null,xhr.status===410?'Arquivo expirado no Samsung.':'Falha HTTP '+xhr.status);return}
  // Download do servidor é application/octet-stream. Reconstruir o MIME preserva
  // reprodução de video/audio via URL temporária sem expor o token em HTML.
  var mime=String(m.file.mime||'application/octet-stream').split(';')[0].toLowerCase();
  var blob=new Blob([xhr.response],{type:mime});done(blob,'')};
 xhr.onerror=xhr.ontimeout=function(){done(null,'Falha de rede ao carregar mídia.')};
 try{xhr.send()}catch(e){done(null,'Falha no carregamento.')}
}
// HF14 preview viewer: open media only by direct user action; stop video on close.
function teamMediaOpen(kind,url,name){
 var modal=$('teamMediaLightbox'),body=$('teamMediaLightboxBody'),title=$('teamMediaLightboxTitle');
 if(!modal||!body)return;
 body.textContent='';title.textContent=String(name||'Arquivo');
 var media=document.createElement(kind==='video'?'video':'img');
 if(kind==='video'){media.controls=true;media.playsInline=true;media.preload='metadata';media.onerror=function(){body.textContent='Este vídeo não é compatível com o navegador. Use Baixar arquivo para acessar o original.'}}else{media.alt=String(name||'Imagem')}
 media.src=url;body.appendChild(media);modal.hidden=false;$('teamMediaLightboxClose').focus();
}
function teamMediaClose(){var modal=$('teamMediaLightbox');if(!modal)return;
 var body=$('teamMediaLightboxBody');if(body){var v=body.querySelector('video');if(v){try{v.pause()}catch(e){}v.removeAttribute('src');try{v.load()}catch(e){}}body.textContent=''}
 modal.hidden=true;
}
$('teamMediaLightboxClose').onclick=teamMediaClose;
$('teamMediaLightbox').addEventListener('click',function(e){if(e.target===this)teamMediaClose()});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!$('teamMediaLightbox').hidden)teamMediaClose()});
function teamFilePreview(item,m){
 if(!m||m.kind!=='file'||!m.file)return;
 var f=m.file,mime=String(f.mime||'').toLowerCase(),fileName=String(f.name||'');
 // Classificar extensoes quando o transporte retorna application/octet-stream.
 // SVG/HTML nunca entram no visualizador para impedir conteudo ativo.
 var ext=(fileName.toLowerCase().match(/\.([a-z0-9]+)$/)||[])[1]||'';
 var imageOk=/^(jpg|jpeg|png|webp|gif|avif|heic|heif|bmp)$/.test(ext);
 var videoOk=/^(mp4|webm|mov|m4v|ogv)$/.test(ext);
 var audioOk=/^(mp3|m4a|aac|ogg|oga|wav|flac)$/.test(ext);
 var kind=(mime.indexOf('image/')===0||imageOk)&&mime!=='image/svg+xml'?'image':((mime.indexOf('video/')===0||videoOk)?'video':((mime.indexOf('audio/')===0||audioOk)?'audio':''));
 if(ext==='svg'||ext==='html'||ext==='htm')kind='';
 if(!kind||(!LOCAL_MODE&&f.available_remote===false))return;
 var area=document.createElement('div');area.className='teamAttachmentMedia';item.appendChild(area);
 // HEIC/HEIF: tentar decodificacao nativa se disponivel; sem assumir suporte.
 // Em Chrome/Edge geralmente requer miniatura JPEG/WebP processada fora do Samsung.
 var maybeHeic=/\.(heic|heif)$/i.test(fileName)||/^image\/(heic|heif)/.test(mime);
 var generation=teamMediaGeneration,loading=false,shown=false;
 function load(){
  if(loading||shown)return;loading=true;area.textContent='';
  var waiting=document.createElement('span');waiting.className='teamMediaHint';waiting.textContent='Carregando '+(kind==='image'?'imagem':'mídia')+'…';area.appendChild(waiting);
  teamMediaFetch(m,function(blob,error){
   loading=false;if(generation!==teamMediaGeneration||!item.parentNode)return;
   area.textContent='';
   if(!blob){var retry=teamButton('Tentar novamente',load);retry.className='teamAttachmentAction';area.appendChild(retry);var e=document.createElement('div');e.className='teamMediaError';e.textContent=error;area.appendChild(e);return}
   var url=URL.createObjectURL(blob);teamMediaUrls.push(url);shown=true;
   if(kind==='image'){
    var wrap=document.createElement('button');wrap.type='button';wrap.className='teamThumbButton';wrap.title='Toque para ampliar a foto';wrap.setAttribute('aria-label','Ampliar ou reduzir imagem');
    var img=document.createElement('img');img.className='teamThumb';img.alt=String(f.name||'Imagem recebida');img.src=url;
    img.onerror=function(){area.textContent='';var e=document.createElement('div');e.className='teamMediaError';e.textContent=maybeHeic?'HEIC/HEIF não é exibido neste navegador. Baixe o original; a conversão de prévias JPEG/WebP pelo PC está prevista na próxima integração.':'Prévia não disponível neste navegador. O arquivo original pode ser baixado.';area.appendChild(e);};
    wrap.appendChild(img);wrap.onclick=function(){teamMediaOpen('image',url,String(f.name||'Imagem'))};area.appendChild(wrap);
   }else if(kind==='video'){
    var open=teamButton('▶ Assistir vídeo',function(){teamMediaOpen('video',url,String(f.name||'Vídeo'))});
    open.className='teamMediaPlaceholder';area.appendChild(open);
    // Vídeo só aparece em tela dedicada após toque; sem autoplay.
   }else{
    var media=document.createElement('audio');media.className='teamMediaPlayer';media.controls=true;media.src=url;area.appendChild(media);
   }
  });
 }
 if(kind==='image'&&Number(f.size||0)<=4*1024*1024){
  var thumb=document.createElement('span');thumb.className='teamMediaHint';thumb.textContent='Miniatura · toque para ampliar';area.appendChild(thumb);
  if('IntersectionObserver' in window){
   if(!teamThumbObserver)teamThumbObserver=new IntersectionObserver(function(entries){entries.forEach(function(entry){if(entry.isIntersecting){teamThumbObserver.unobserve(entry.target);if(entry.target._stageLoad)entry.target._stageLoad()}})},{root:$('teamMessages'),rootMargin:'120px 0px'});
   area._stageLoad=load;teamThumbObserver.observe(area);
  }else{load()}
 }else{
  var btn=document.createElement('button');btn.type='button';btn.className='teamMediaPlaceholder';
  var icon=document.createElement('span');icon.className='teamMediaIcon';icon.textContent=kind==='image'?'🖼️':(kind==='video'?'▶':'♫');
  var detail=document.createElement('span');detail.textContent=kind==='image'?'Ver imagem':(kind==='video'?'Assistir vídeo':'Ouvir áudio');
  var desc=document.createElement('span');desc.className='teamMediaHint';desc.textContent=kind==='image'?'Toque para carregar a miniatura':(kind==='video'?'Abre somente ao tocar':'Abrir o player de áudio');detail.appendChild(desc);
  btn.appendChild(icon);btn.appendChild(detail);btn.onclick=load;area.appendChild(btn);
 }
}
function teamFileCard(item,m){if(m.kind!=='file'||!m.file)return;var f=m.file,card=document.createElement('div');card.className='teamAttachment';
 var head=document.createElement('div');head.className='teamAttachmentHead';
 var icon=document.createElement('span');icon.className='teamAttachmentIcon';icon.textContent=String(f.mime||'').indexOf('image/')===0?'🖼️':String(f.mime||'').indexOf('video/')===0?'🎬':String(f.mime||'').indexOf('audio/')===0?'🎵':'📎';head.appendChild(icon);
 var detail=document.createElement('div');var name=document.createElement('div');name.className='teamAttachmentName';name.textContent=f.name||'Arquivo';detail.appendChild(name);
 var meta=document.createElement('div');meta.className='teamAttachmentMeta';meta.textContent=teamFileSize(f.size)+' · '+(!LOCAL_MODE&&!f.available_remote?(f.available_pc?'Disponível somente na rede local':'Arquivo temporário indisponível'):(f.available_pc?'Salvo no PC':'Temporário no Samsung'));detail.appendChild(meta);head.appendChild(detail);card.appendChild(head);item.appendChild(card);
 teamFilePreview(card,m)
}
function teamCopyLink(url){if(!url)return;function fallback(){var input=document.createElement('textarea');input.value=url;input.style.position='fixed';input.style.opacity='0';document.body.appendChild(input);input.select();var ok=false;try{ok=document.execCommand('copy')}catch(e){}document.body.removeChild(input);if(ok)teamInfo('✓ Link copiado.',false);else window.prompt('Copie o link:',url)}
 if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(url).then(function(){teamInfo('✓ Link copiado.',false)}).catch(fallback)}else fallback()}
function teamShareMessage(m){
 if(!m)return;
 var title='Stage Companion · Equipe',text=String(m.body||''),url=String(m.url||'');
 if(m.kind==='file'&&m.file){
  if(!navigator.share){teamInfo('Compartilhamento nativo indisponível. Use Baixar arquivo.',true);return}
  teamInfo('Preparando anexo para compartilhar…',false);
  teamMediaFetch(m,function(blob,error){
   if(!blob){teamInfo(error||'Arquivo indisponível para compartilhar.',true);return}
   try{
    var file=new File([blob],String(m.file.name||'arquivo'),{type:String(m.file.mime||'application/octet-stream')});
    if(navigator.canShare&&!navigator.canShare({files:[file]})){teamInfo('Este navegador não permite compartilhar este arquivo. Use Baixar arquivo.',true);return}
    navigator.share({files:[file],title:title}).then(function(){teamInfo('Compartilhamento concluído.',false)}).catch(function(e){if(e&&e.name!=='AbortError')teamInfo('Não foi possível compartilhar. Use Baixar arquivo.',true)});
   }catch(e){teamInfo('Compartilhamento não suportado para este arquivo.',true)}
  });return
 }
 if(navigator.share){
  var payload={title:title};if(text)payload.text=text;if(url)payload.url=url;
  navigator.share(payload).catch(function(e){if(e&&e.name!=='AbortError')teamCopyLink(url||text)});
 }else{teamCopyLink(url||text)}
}
function teamButton(t,handler){var b=document.createElement('button');b.type='button';b.textContent=t;b.onclick=handler;return b}
// HF11: controles transport iOS, somente no receptor vinculado e autorizado.
function teamControl(icon,label,command,message,role){
 var b=teamButton(icon+' '+label,function(){
  if(b.disabled)return;
  b.disabled=true;b.setAttribute('aria-busy','true');
  teamLocalPlaybackCommand(command,message,b);
  setTimeout(function(){b.disabled=false;b.removeAttribute('aria-busy')},1100);
 });
 b.className='teamIosTransport '+(role==='primary'?'teamIosPrimary':'');
 b.setAttribute('aria-label',label+' playback');
 b.setAttribute('data-transport',command);
 return b;
}

function teamComposerOpen(open){
 var composer=$('teamComposer'),editing=!!teamEditId;
 composer.style.display=open?'block':'none';composer.setAttribute('data-mode',editing?'edit':'settings');
 $('teamComposeToggle').setAttribute('aria-expanded',String(!!open));
 rolePaintToggle(open,editing);
 $('teamCancelEdit').textContent=editing?'Cancelar edição':'Fechar opções';
}
function teamKindChanged(){
 var editing=!!teamEditId;
 var url=teamDetectedUrl($('teamBody').value);
 var canLink=teamAssociationOnly||(editing?!!teamVideoId(url):!!teamVideoId(url));
 $('teamTargetField').style.display=canLink?'':'none';
 $('teamSong').disabled=!canLink;
 $('teamBody').readOnly=teamAssociationOnly;
 $('teamBody').placeholder=teamAssociationOnly?'Vínculo de mensagem do operador (conteúdo protegido)':(editing?'Editar mensagem ou link do YouTube...':'Mensagem ou link do YouTube...');
}
function teamDetectedUrl(text){var match=String(text||'').match(/https:\/\/[^\s<>"']+/i);return match?match[0].replace(/[),.;:!?\]}]+$/,''):''}
function teamReset(){teamAssociationOnly=false;$('teamBody').readOnly=false;$('teamKind').disabled=false;teamEditId='';teamEditRev=0;$('teamKind').value='text';$('teamBody').value='';$('teamUrl').value='';$('teamSong').value='';$('teamSend').textContent='➤';teamKindChanged();teamComposerOpen(false);teamResizeInput()}
function teamStartEdit(id){var m=(teamData.messages||[]).filter(function(x){return x.id===id})[0];if(!m||m.kind==='file')return;
 var youtube=!!teamVideoId(m.url);
 teamAssociationOnly=!LOCAL_MODE&&!m.can_edit;
 if(teamAssociationOnly&&!youtube){teamInfo('Edição integral reservada ao operador. Os links do YouTube podem ter seu vínculo alterado aqui.',true);return}
 teamEditId=id;teamEditRev=Number(m.edit_rev||0);
 $('teamKind').value='text';
 // HF10: url e texto sao editados na mesma caixa; a API continua detectando o tipo.
 $('teamBody').value=[m.body||'',m.url||''].filter(Boolean).join('\n');$('teamUrl').value='';
 teamKindChanged();
 // A selecao por nome preserva a referencia exata de um hino ja vinculado.
 if(m.target_ref&&$('teamSong').querySelector('option[value="'+m.target_ref+'"]')===null){
  var keep=document.createElement('option');keep.value=m.target_ref;keep.textContent=m.target&&m.target.name||'Pessoa vinculada';$('teamSong').appendChild(keep);
 }
 $('teamSong').value=m.target_ref||'';
 $('teamSend').textContent=teamAssociationOnly?'✓ Salvar vínculo':'✓ Salvar edição';teamComposerOpen(true);
 $('teamComposer').scrollTop=0;
 if(teamAssociationOnly){teamInfo('Selecione apenas o vínculo; conteúdo do operador protegido.',false);$('teamSong').focus()}
 else $('teamBody').focus();
 teamResizeInput()}
function teamRemoveOwn(m){if(!m||!m.can_delete||LOCAL_MODE)return;if(!window.confirm('Excluir esta mensagem enviada por esta PWA? A exclusão será sincronizada.'))return;
 teamInfo('Excluindo mensagem…',false);request('POST',teamEndpoint(),{action:'delete',id:m.id,expected_edit_rev:Number(m.edit_rev||0)},true,function(ok,j){if(!ok||!j.ok){teamInfo('Não foi possível excluir: '+(j.error||'rede'),true);teamLoad();return}teamData.revision=-1;teamInfo('Mensagem excluída. Sincronizando…',false);teamLoad()})}
// HF13: remote controllers are separate from the single playback receiver.
var teamRemoteToken='';try{teamRemoteToken=localStorage.getItem('sc_playback_remote_hf13')||''}catch(e){}
function teamCanControl(){return (teamPlaybackActive&&teamPlaybackAuthorized())||!!teamRemoteToken}
function teamRemoteInfo(text,isError){$('teamRemoteStatus').textContent=text;$('teamRemoteStatus').style.color=isError?'#ffb9c4':'#b2efd1'}
$('teamRemoteToggle').onclick=function(){var c=$('teamRemoteCard');c.hidden=!c.hidden;$('teamAdminCard').hidden=true;if(teamAdminTimer){clearInterval(teamAdminTimer);teamAdminTimer=null}if(!c.hidden)teamRemoteInfo(teamRemoteToken?'Controle remoto vinculado a este navegador.':'Digite um código de controle remoto.',false)};
$('teamRemotePair').onclick=function(){var code=String($('teamRemoteCode').value||'').trim();if(!/^\d{6}$/.test(code)){teamRemoteInfo('Informe os seis dígitos do código.',true);return}
 var x=new XMLHttpRequest();x.open('POST','/api/playback/remote-pair',true);x.timeout=9000;x.setRequestHeader('Content-Type','application/json');x.onload=function(){var d={};try{d=JSON.parse(x.responseText)}catch(e){}if(x.status===200&&d.ok&&d.token){teamRemoteToken=d.token;try{localStorage.setItem('sc_playback_remote_hf13',d.token)}catch(e){}$('teamRemoteCode').value='';teamRemoteInfo('✓ Controle remoto vinculado sem substituir o PC Playback.',false);teamData.revision=-1;teamLoad();teamPollPlaybackState()}else teamRemoteInfo(d.error==='invalid_pair_code'?'Código inválido ou expirado. Peça outro ao operador.':d.error==='rate_limited'?'Muitas tentativas. Tente novamente mais tarde.':'Não foi possível vincular: '+(d.error||'rede'),true)};x.onerror=x.ontimeout=function(){teamRemoteInfo('Falha de conexão.',true)};x.send(JSON.stringify({code:code,name:teamSenderSaved||'Controle PWA'}));};
$('teamRemoteUnpair').onclick=function(){if(!teamRemoteToken)return;if(!window.confirm('Desvincular este controle remoto? Ele deixará de controlar o PC Playback.'))return;
 var old=teamRemoteToken;var x=new XMLHttpRequest();x.open('POST','/api/playback/remote-unpair',true);x.timeout=9000;x.setRequestHeader('X-Remote-Token',old);x.setRequestHeader('Content-Type','application/json');x.onload=function(){if(x.status===200||x.status===401){teamRemoteToken='';try{localStorage.removeItem('sc_playback_remote_hf13')}catch(e){}teamRemoteInfo('Controle desvinculado deste navegador.',false);teamData.revision=-1;teamLoad()}else teamRemoteInfo('Erro ao desvincular, tente novamente.',true)};x.onerror=function(){teamRemoteInfo('Sem conexão para desvincular.',true)};x.send('{}');};
var roleCard=$('teamRoleCard'),roleBox=roleCard&&roleCard.getAttribute('data-role-enrollment')==='on'?roleCard:null,roleStatus=$('teamRoleStatus'),roleKey='sc_pc2_device_role_nonce_v1';
var roleBusy=false,roleApplied='',rolePlayerRelease=null,roleState='',roleLinkedName='',roleNameDirty=false;
function roleSecret(create){
 try{
  var key=localStorage.getItem(roleKey);
  if(!key&&create){
   var b=window.crypto.getRandomValues(new Uint8Array(32));
   key=Array.from(b,function(x){return x.toString(16).padStart(2,'0')}).join('');
   localStorage.setItem(roleKey,key);
  }
  return key||'';
 }catch(e){return ''}
}
function roleClosePlayer(){
 var a=$('teamPlaybackInline'),f=$('teamPlaybackFrame'),b=$('teamPlaybackToggle');
 if(teamPlaybackActive&&f)f.setAttribute('src','about:blank');
 teamPlaybackActive=false;if(a)a.hidden=true;
 if(b){b.setAttribute('aria-expanded','false');b.textContent='▶ Ativar Playback nesta PWA'}
 localStorage.removeItem(teamPlaybackKey);
 if(rolePlayerRelease){rolePlayerRelease();rolePlayerRelease=null}
}
function roleStartPlayer(){
 if(teamPlaybackActive)return;
 if(navigator.locks&&navigator.locks.request){
  navigator.locks.request('stage-pc2-managed-player',{ifAvailable:true},function(lock){
   if(!lock){roleStatus.textContent='Receptor já aberto em outra aba deste perfil.';return}
   if(roleState!=='principal'&&roleState!=='reserva')return;
   teamPlaybackSet(true);
   return new Promise(function(resolve){rolePlayerRelease=resolve});
  }).catch(function(){roleStatus.textContent='Não foi possível abrir o player neste perfil.'});
 }else teamPlaybackSet(true);
}
function rolePaintToggle(open,editing){
 var b=$('teamComposeToggle');if(!b)return;
 var name=roleLinkedName||teamSenderSaved||'';
 b.textContent=editing?'✕ Cancelar edição':open?'⚙ Fechar opções':name?'⚙ '+name:'⚙ Nome e vínculo';
 b.setAttribute('aria-label',editing?'Cancelar edição':open?'Fechar opções':'Nome e vínculo'+(name?' · '+name:''));
}
function rolePaintIdentity(j){
 roleLinkedName=String(j.name||'');
 if(!roleNameDirty&&roleLinkedName)$('teamRoleName').value=roleLinkedName;
 rolePaintToggle($('teamComposer').style.display!=='none',!!teamEditId);
}
function roleApply(j){
 var roles={pendente:'Aguardando aprovação no plugin.',portaria:'Portaria · sem controle de reprodução',
  remote:'Controle remoto · envia comandos, não toca',principal:'Playback Principal',reserva:'Playback Reserva',
  revogado:'Vínculo removido. Peça acesso novamente.'};
 var line=roles[j.role]||'Aguardando';
 if(roleStatus.textContent!==line)roleStatus.textContent=line;
 rolePaintIdentity(j);
 if(j.role==='pendente'||roleApplied===j.revision)return;
 roleClosePlayer();
 roleState=j.role;roleApplied=j.revision;
 localStorage.removeItem('sc_playback_token');
 localStorage.removeItem('sc_playback_remote_hf13');
 teamRemoteToken='';teamPlaybackSnapshot=null;
 if(j.role==='principal'||j.role==='reserva'){
  if(j.token){localStorage.setItem('sc_playback_token',j.token);roleStartPlayer()}
 }else if(j.role==='remote'&&j.token){
  teamRemoteToken=j.token;localStorage.setItem('sc_playback_remote_hf13',j.token);
 }
 if(teamData){teamData.revision=-1;teamLoad()}
 teamPollPlaybackState();
}
function roleBeat(ask){
 if(!tok||LOCAL_MODE||roleBusy)return;
 var secret=roleSecret(ask);
 if(!secret){if(ask)roleStatus.textContent='Não foi possível salvar o vínculo neste navegador.';return}
 var name=trim($('teamRoleName').value||teamSenderSaved||'');
 if(ask&&!name){roleStatus.textContent='Digite como este aparelho deve aparecer no plugin.';$('teamRoleName').focus();return}
 roleBusy=true;
 var data={action:ask?'request':'status',browser_key:secret};
 if(ask){data.name=name;data.old_receiver=localStorage.getItem('sc_playback_token')||'';data.old_remote=teamRemoteToken}
 request('POST','/api/pwa/pc2-role-device',data,true,function(ok,j){
  roleBusy=false;
  if(ok&&j&&j.ok){
   if(ask){
    roleNameDirty=false;
    $('teamSenderName').value=j.name||name;
    teamIdentityCommit();
   }
   roleApply(j);
   if(ask){
    teamComposerOpen(false);
    teamInfo(j.role==='pendente'?'Nome salvo. Aguardando aprovação no plugin.':'Nome atualizado, vínculo mantido.',false);
   }
  }else if(ask)roleStatus.textContent='Não foi possível salvar: '+(j.error||'verifique a conexão');
 });
}
if(roleBox){
 roleBox.hidden=false;
 $('teamRoleName').value=teamSenderSaved||'';
 $('teamRoleName').oninput=function(){roleNameDirty=true};
 $('teamRoleName').onkeydown=function(e){if(e.key==='Enter'){e.preventDefault();roleBeat(true)}};
 $('teamRoleAsk').onclick=function(){roleBeat(true)};
 rolePaintToggle(false,false);
 setInterval(function(){roleBeat(false)},2500);
 setTimeout(function(){roleBeat(false)},850);
}

var teamRemoteDeadline=0;
function teamRemoteTick(){if(!teamRemoteDeadline)return;var seconds=Math.max(0,Math.ceil((teamRemoteDeadline-Date.now())/1000));$('teamRemoteExpires').textContent=seconds?'Expira em '+Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0'):'Código expirado';if(!seconds)teamRemoteDeadline=0}
setInterval(teamRemoteTick,1000);
$('teamRemoteGenerate').onclick=function(){var admin=String($('teamRemoteAdmin').value||'').trim();if(!admin){teamRemoteInfo('Informe a credencial do operador em Sou operador: gerar código.',true);return}
 var x=new XMLHttpRequest();x.open('POST','/api/pc/playback',true);x.timeout=8500;x.setRequestHeader('X-PC-Token',admin);x.setRequestHeader('Content-Type','application/json');x.onload=function(){var d={};try{d=JSON.parse(x.responseText)}catch(e){}if(x.status===200&&d.ok){teamRemoteDeadline=Date.now()+Number(d.expires_seconds||600)*1000;teamRemoteInfo('Código para o outro aparelho: '+d.code+' · válido por 10 minutos. Não substitui o receptor.',false);teamRemoteTick()}else teamRemoteInfo('Operador não autorizado ou erro: '+(d.error||'rede'),true)};x.onerror=x.ontimeout=function(){teamRemoteInfo('Não foi possível gerar código.',true)};x.send(JSON.stringify({action:'pair_remote'}));};
// HF12: transport reflects confirmed Playback receiver state, not speculative click state.
var teamPlaybackSnapshot=null,teamPlaybackStatusTimer=0,teamPlaybackStatusBusy=false,teamPlaybackAwaitSeq=0,teamPlaybackCommandAt=0,teamPlaybackFeedbackTimer=0;
function teamPlaybackSongId(m){return teamVideoId(m&&m.url||'')||''}
function teamPlaybackCurrentId(){return teamVideoId(teamPlaybackSnapshot&&teamPlaybackSnapshot.media&&teamPlaybackSnapshot.media.url||'')||''}
function teamPlaybackIsPlaying(m){return !!(teamPlaybackSnapshot&&teamPlaybackSnapshot.online&&teamPlaybackSnapshot.status==='reproduzindo'&&teamPlaybackSongId(m)===teamPlaybackCurrentId())}
function scPlaybackRings(s,sameMedia){
 var r={toggle:'',stop:'',detail:''};
 if(!s||!s.online||!sameMedia)return r;
 var c=s.command||'';
 if(s.pending){
  if(c==='stop')r.stop='waiting';
  if(c==='play'||c==='pause')r.toggle='waiting';
  r.detail='Aguardando confirmação do receptor';return r;
 }
 if(s.status==='reproduzindo'){r.toggle='playing';r.detail='Tocando';return r}
 if(c==='stop'&&s.status==='pronto'&&s.ack_result&&Number(s.ack_result.seq)===Number(s.seq)&&s.ack_result.status==='pronto'){
  r.stop='stopped';r.detail='Parado';
 }else if(c==='restart'&&s.ack_result&&Number(s.ack_result.seq)===Number(s.seq)&&s.ack_result.status==='pausado'){
  r.detail='No início, pronto para dar Play';
 }else if(s.status==='pausado')r.detail='Pausado';
 return r;
}
function scSetPlaybackRing(b,tone,detail){
 if(!b)return;
 if(tone)b.setAttribute('data-shared-playback-tone',tone);
 else b.removeAttribute('data-shared-playback-tone');
 if(detail)b.setAttribute('data-shared-playback-state',detail);
 else b.removeAttribute('data-shared-playback-state');
}
function teamRefreshTransport(){
 var active=teamPlaybackSnapshot&&teamPlaybackSnapshot.online;
 var cards=document.querySelectorAll('#teamSheet .teamIosToggle');
 for(var i=0;i<cards.length;i++){
  var b=cards[i],sameMedia=!!(active&&teamPlaybackCurrentId()&&b.getAttribute('data-playback-song-id')===teamPlaybackCurrentId());
  var playing=sameMedia&&teamPlaybackSnapshot.status==='reproduzindo',ring=scPlaybackRings(teamPlaybackSnapshot,sameMedia);
  b.setAttribute('data-playing',playing?'yes':'no');b.textContent=playing?'Ⅱ Pausar':'▶ Play';
  b.setAttribute('aria-label',(playing?'Pausar playback':'Reproduzir playback')+(ring.detail?' · '+ring.detail:''));
  scSetPlaybackRing(b,ring.toggle,ring.detail);
  var stop=b.parentNode.querySelector('[data-transport="stop"]');
  scSetPlaybackRing(stop,ring.stop,ring.detail);
  if(stop)stop.setAttribute('aria-label','Parar playback'+(ring.detail?' · '+ring.detail:''));
 }
}
function teamPollPlaybackState(){
 if(teamPlaybackStatusBusy)return;
 if(!teamCanControl()){teamPlaybackSnapshot=null;teamRefreshTransport();return}
 var receiver=teamPlaybackActive&&teamPlaybackAuthorized();var x=new XMLHttpRequest();x.open('GET',receiver?'/api/playback/local-status':'/api/playback/remote-status',true);x.timeout=6500;
 x.setRequestHeader(receiver?'X-Playback-Token':'X-Remote-Token',receiver?localStorage.getItem('sc_playback_token'):teamRemoteToken);
 teamPlaybackStatusBusy=true;
 x.onload=function(){teamPlaybackStatusBusy=false;try{teamPlaybackSnapshot=x.status===200?JSON.parse(x.responseText):null}catch(e){teamPlaybackSnapshot=null}teamRefreshTransport();
  if(teamPlaybackAwaitSeq&&teamMirrorResult(teamPlaybackAwaitSeq,teamPlaybackSnapshot)){}
  else if(teamPlaybackAwaitSeq&&teamPlaybackSnapshot&&teamPlaybackSnapshot.ack_result&&Number(teamPlaybackSnapshot.ack_result.seq)===teamPlaybackAwaitSeq){
   var elapsed=Date.now()-teamPlaybackCommandAt,result=teamPlaybackSnapshot.ack_result,st=result.status;teamPlaybackAwaitSeq=0;
   teamInfo((st==='erro'?'Playback falhou: ':'✓ Receptor confirmou em '+elapsed+' ms · ')+(result.detail||st),st==='erro');
  }else if(teamPlaybackAwaitSeq&&teamPlaybackSnapshot&&Number(teamPlaybackSnapshot.seq)>teamPlaybackAwaitSeq){
   teamPlaybackAwaitSeq=0;teamMirrorMark('bad','!','Comando substituído');teamInfo('Comando substituído. Não houve confirmação do receptor para este pedido.',true);
  }else if(teamPlaybackAwaitSeq&&teamPlaybackSnapshot&&!teamPlaybackSnapshot.online){
   teamPlaybackAwaitSeq=0;teamMirrorMark('bad','!','Receptor offline');teamInfo('Receptor offline: comando não confirmado.',true);
  }else if(teamPlaybackAwaitSeq&&Date.now()-teamPlaybackCommandAt>8500){
   teamPlaybackAwaitSeq=0;teamMirrorMark('bad','!','Sem confirmação');teamInfo('Sem confirmação do receptor. Veja se o PC Playback está conectado.',true);
  }
  if(teamPlaybackAwaitSeq)setTimeout(teamPollPlaybackState,250);
 };
 x.onerror=x.ontimeout=function(){teamPlaybackStatusBusy=false;teamPlaybackSnapshot=null;teamRefreshTransport();if(teamPlaybackAwaitSeq&&Date.now()-teamPlaybackCommandAt>8500){teamPlaybackAwaitSeq=0;teamInfo('Rede indisponível: comando não confirmado.',true)}};x.send();
}
function teamPlayPauseButton(m){
 var b=teamButton('▶ Play',function(){if(b.disabled)return;
  var cmd=teamPlaybackIsPlaying(m)?'pause':'play';b.disabled=true;teamLocalPlaybackCommand(cmd,m,b);
  setTimeout(function(){b.disabled=false;teamPollPlaybackState()},700);
 });
 b.className='teamIosTransport teamIosPrimary teamIosToggle';b.setAttribute('data-playback-song-id',teamPlaybackSongId(m));
 b.setAttribute('aria-label','Reproduzir ou pausar playback');return b;
}
teamPlaybackStatusTimer=setInterval(function(){if(teamPlaybackAwaitSeq||!document.hidden)teamPollPlaybackState()},850);
var teamMirrorButton=null;
function teamMirrorMark(tone,label,detail){
 if(!teamMirrorButton)return;
 teamMirrorButton.dataset.mirrorTone=tone;teamMirrorButton.dataset.mirrorBadge=label;
 teamMirrorButton.title=detail||label;
 teamMirrorButton.setAttribute('aria-description',detail||label);
}
function teamMirrorResult(expected,s){
 if(!s||Number(s.seq)!==expected||!Array.isArray(s.receivers))return false;
 var rows=s.receivers.filter(function(r){return r.requested});
 if(!rows.length)return false;
 var good=rows.filter(function(r){return r.phase==='confirmado'}).length;
 var waiting=rows.some(function(r){return r.phase==='enviado'||r.phase==='recebido'});
 var details=rows.map(function(r){return r.name+': '+r.phase.replace(/_/g,' ')}).join(' · ');
 var n=good+'/'+rows.length;
 teamMirrorMark(waiting?'waiting':good===rows.length?'ok':'bad',n,details);
 if(!waiting){teamPlaybackAwaitSeq=0;teamInfo(good===rows.length?(s.command==='restart'?'Voltou ao início. Pronto para dar Play.':'Comando confirmado.'):'Confirmação incompleta: '+details,good!==rows.length)}
 return true;
}
function teamLocalPlaybackCommand(command,m,b){
 if(teamPlaybackAwaitSeq&&command!=='stop')return;
 if(command==='stop')teamPlaybackAwaitSeq=0;
 teamMirrorButton=b||null;
 teamMirrorMark('waiting','…','Aguardando confirmação dos receptores');
 if(!teamCanControl()){teamInfo('Vincule este navegador como receptor ou controle remoto.',true);return}
 var token='';try{token=localStorage.getItem('sc_playback_token')||''}catch(e){}
 if(!token&&!teamRemoteToken){teamInfo('Dispositivo não pareado.',true);return}
 var payload={command:command};if(command==='play'&&m&&teamVideoId(m.url))payload.media={kind:'youtube',url:m.url};
 var receiver=teamPlaybackActive&&teamPlaybackAuthorized(),started=Date.now();var x=new XMLHttpRequest();x.open('POST',receiver?'/api/playback/local-control':'/api/playback/remote-control',true);x.timeout=9500;x.setRequestHeader('Content-Type','application/json');x.setRequestHeader(receiver?'X-Playback-Token':'X-Remote-Token',receiver?token:teamRemoteToken);
 x.onload=function(){var j={};try{j=JSON.parse(x.responseText||'{}')}catch(e){}if(x.status>=200&&x.status<300&&j.ok){teamPlaybackAwaitSeq=Number(j.seq)||0;teamPlaybackCommandAt=started;teamInfo('✓ Comando aceito em '+(Date.now()-started)+' ms; aguardando receptor.',false);teamPollPlaybackState()}else {teamMirrorMark('bad','!','Comando não aceito');teamInfo('Playback: '+(j.error||'erro de autorização'),true)}};
 x.onerror=x.ontimeout=function(){teamMirrorMark('bad','!','Falha de rede');teamInfo('Playback: falha de rede.',true)};x.send(JSON.stringify(payload))}
function teamPaint(d){teamMediaCleanup();teamData=d;var box=$('teamMessages');var stayNearBottom=box.scrollHeight-box.scrollTop-box.clientHeight<80;var priorScroll=box.scrollTop;box.textContent='';(d.messages||[]).forEach(function(m){var item=document.createElement('div');item.className='teamMessage';var head=document.createElement('small');var shownSender=trim(m.sender_name||'')||(m.sender==='Recepcao'?'Recepção':(m.sender||'Equipe'));head.textContent=shownSender+' · '+new Date((m.created_at||0)*1000).toLocaleString('pt-BR')+(m.edited_at?' · Editada':'');item.appendChild(head);if(m.can_delete&&!LOCAL_MODE){var del=document.createElement('button');del.type='button';del.className='teamOwnDelete';del.textContent='×';del.title='Excluir esta mensagem';del.setAttribute('aria-label','Excluir mensagem própria');del.onclick=function(){teamRemoveOwn(m)};item.appendChild(del)}if(m.target&&m.target.hymn){var singer=document.createElement('div');singer.className='teamSinger';singer.textContent=m.target.name||'Louvor';item.appendChild(singer);var hymn=document.createElement('div');hymn.className='teamHymn';hymn.textContent=m.target.hymn;item.appendChild(hymn)}if(m.body){var txt=document.createElement('div');txt.className='teamBody';txt.textContent=m.body;item.appendChild(txt)}if(m.url)teamAppendLink(item,m);teamFileCard(item,m);var actions=document.createElement('div');actions.className='teamMsgActions';if(teamCanControl()&&teamVideoId(m.url)){actions.appendChild(teamPlayPauseButton(m));actions.appendChild(teamControl('■','Parar','stop',m,'neutral'));actions.appendChild(teamControl('↤','Início','restart',m,'neutral'))}if(m.kind==='file'&&m.file){actions.appendChild(teamButton('Baixar arquivo',function(){teamFileDownload(m)}));}if(m.url){actions.appendChild(teamButton('Abrir',function(){window.open(m.url,'_blank','noopener,noreferrer')}))}if(m.kind!=='file'){
 if(LOCAL_MODE||m.can_edit)actions.appendChild(teamButton('Editar',function(){teamStartEdit(m.id)}));
 else if(teamVideoId(m.url))actions.appendChild(teamButton('Editar vínculo',function(){teamStartEdit(m.id)}));
 }if(m.kind==='file'||m.url||m.body)actions.appendChild(teamButton('Compartilhar',function(){teamShareMessage(m)}));item.appendChild(actions);box.appendChild(item)});box.scrollTop=stayNearBottom?box.scrollHeight:priorScroll;teamRefreshTransport();
var sel=$('teamSong'),current=sel.value;sel.textContent='';var option=document.createElement('option');option.value='';option.textContent='Sem vínculo';sel.appendChild(option);
// HF10: nomes limpos e unicos; codigo preserva a referencia exata ao hino por baixo.
// Se houver varios hinos da mesma pessoa, mantemos a referencia ja associada ao editar.
var choices={},order=[];
var edited=(d.messages||[]).filter(function(m){return m.id===teamEditId})[0];
var exactRef=edited&&edited.target_ref||current;
(d.songs||[]).forEach(function(song){var label=trim(song.name||'');if(!label||song.ambiguous)return;var key=label.toLocaleLowerCase('pt-BR');if(!choices[key]){choices[key]=song;order.push(key)}if(song.ref===exactRef)choices[key]=song});
order.forEach(function(key){var song=choices[key],o=document.createElement('option');o.value=song.ref;o.textContent=song.name;sel.appendChild(o)});
sel.value=current;if(sel.selectedIndex<0)sel.value='';}
var teamNotifyIds=[],teamNotifyReady=false,teamNotifyEnabled=false,teamUnreadCount=0,teamTitleBase=document.title,teamAudioContext=null;
try{var cached=JSON.parse(localStorage.getItem('sc_team_notice_ids_rc4')||'null');if(Array.isArray(cached)){teamNotifyIds=cached.filter(function(id){return /^[a-f0-9]{20,40}$/i.test(String(id))}).slice(-200);teamNotifyReady=true}teamNotifyEnabled=localStorage.getItem('sc_team_notice_enabled_rc4')==='1'}catch(e){}
function teamNoticeSave(){try{localStorage.setItem('sc_team_notice_ids_rc4',JSON.stringify(teamNotifyIds.slice(-200)))}catch(e){}}
function teamNoticeBadge(){var label=$('teamUnread');if(!label)return;label.hidden=teamUnreadCount<1;label.textContent=teamUnreadCount>99?'99+':String(teamUnreadCount);document.title=(teamUnreadCount?'('+teamUnreadCount+') ':'')+teamTitleBase}
function teamNoticeLabel(){$('teamNoticeSwitch').textContent=teamNotifyEnabled?'🔔 Desativar avisos':'🔕 Ativar avisos'}
function teamNoticeTone(){if(!teamNotifyEnabled||document.hidden)return;
 try{var A=window.AudioContext||window.webkitAudioContext;if(!A)return;if(!teamAudioContext)teamAudioContext=new A();var ctx=teamAudioContext;if(ctx.state==='suspended')ctx.resume();var o=ctx.createOscillator(),g=ctx.createGain(),t=ctx.currentTime;o.type='sine';o.frequency.setValueAtTime(660,t);g.gain.setValueAtTime(.001,t);g.gain.exponentialRampToValueAtTime(.035,t+.03);g.gain.exponentialRampToValueAtTime(.001,t+.23);o.connect(g);g.connect(ctx.destination);o.start(t);o.stop(t+.25)}catch(e){}
}
function teamNoticeType(m){return m.kind==='file'?'Arquivo recebido':(m.kind==='playback'||!!teamVideoId(m.url)?'Novo playback do YouTube':'Nova mensagem')}
function teamNoticeDeliver(m){if(!teamNotifyEnabled)return;var title=teamNoticeType(m),desc=String(m.sender_name||m.sender||'Equipe')+' · '+String(m.file&&m.file.name||m.body||m.target&&m.target.hymn||'Toque para abrir o chat').slice(0,100);
 if('Notification' in window&&Notification.permission==='granted'&&'serviceWorker' in navigator){navigator.serviceWorker.ready.then(function(reg){if(reg.showNotification)return reg.showNotification(title,{body:desc,tag:'stage-team-'+m.id,icon:'/icon-hf5-192.png',data:{url:'/?open_team=1'}})}).catch(function(){})}
 else if(!document.hidden)toast(title+': '+desc,false);
 teamNoticeTone();
}
function teamNoticeProcess(d){var msgs=d.messages||[],open=activeSheet===$('teamSheet')&&!document.hidden,add=[];
 if(!teamNotifyReady){teamNotifyIds=msgs.map(function(m){return m.id}).filter(Boolean).slice(-200);teamNotifyReady=true;teamNoticeSave();return}
 msgs.forEach(function(m){if(!m||!m.id||teamNotifyIds.indexOf(m.id)>=0)return;teamNotifyIds.push(m.id);
  if(m.sender_name&&teamSenderSaved&&trim(m.sender_name).toLowerCase()===trim(teamSenderSaved).toLowerCase())return;
  add.push(m)
 });
 if(teamNotifyIds.length>200)teamNotifyIds=teamNotifyIds.slice(-200);teamNoticeSave();
 if(add.length)stageClipState('notice');
 if(open){teamUnreadCount=0;teamNoticeBadge();return}
 if(add.length){teamUnreadCount=Math.min(99,teamUnreadCount+add.length);teamNoticeBadge();if(add.length<4)add.forEach(teamNoticeDeliver);else teamNoticeDeliver(add[add.length-1]);}
}
function teamNoticeEnable(){if(teamNotifyEnabled){teamNotifyEnabled=false;try{localStorage.setItem('sc_team_notice_enabled_rc4','0')}catch(e){}teamNoticeLabel();teamInfo('Avisos desativados neste aparelho.',false);return}
 teamNotifyEnabled=true;try{localStorage.setItem('sc_team_notice_enabled_rc4','1')}catch(e){}teamNoticeLabel();
 if('Notification' in window&&Notification.permission==='default'){try{var perm=Notification.requestPermission();if(perm&&typeof perm.then==='function')perm.then(function(value){teamInfo(value==='granted'?'✓ Notificações do sistema autorizadas.':'Avisos na PWA ativos. O navegador não autorizou notificações do sistema.',value!=='granted')}).catch(function(){})}catch(e){teamInfo('Permissão do sistema indisponível; avisos dentro da PWA permanecem ativos.',false)}}
 else teamInfo('✓ Avisos ativados enquanto a PWA estiver em execução.',false);
 teamNoticeTone();
}
$('teamNoticeSwitch').onclick=teamNoticeEnable;teamNoticeLabel();teamNoticeBadge();

function teamLoad(){if(teamBusy||!tok)return;teamBusy=true;var indicator=$('teamStatus');if(teamData.revision<0)teamInfo('Sincronizando…',false);else if(indicator)indicator.setAttribute('data-sync','busy');request('GET',teamEndpoint(),null,!LOCAL_MODE,function(ok,j,code){teamBusy=false;if(!ok||!j.ok){teamInfo('Chat indisponível: '+(j.error||code),true);return}teamNoticeProcess(j);if(teamData.revision!==j.revision||teamData.songs.length!==(j.songs||[]).length)teamPaint(j);teamInfo('Sincronizado · '+(j.messages||[]).length+' mensagens',false)})}
function teamSend(){if(teamUploading||$('teamSend').disabled)return;if(!teamEditId&&(teamSharedFile||($('teamFileInput').files&&$('teamFileInput').files.length))){teamFileUpload();return}
 var kind='text',body=trim($('teamBody').value),url='',target_ref=$('teamSong').value;
 // HF10: texto + URL no mesmo campo; servidor identifica YouTube e links HTTPS.
 if(!teamVideoId(teamDetectedUrl(body)))target_ref='';
 if(!teamAssociationOnly&&!body){teamInfo('Digite uma mensagem ou cole um link.',true);return}
 var oldMsg=teamEditId?(teamData.messages||[]).filter(function(x){return x.id===teamEditId})[0]:null;
 var senderName=oldMsg?String(oldMsg.sender_name||''):teamSenderForSend();
 var data=teamAssociationOnly?
  {action:'relink',id:teamEditId,expected_edit_rev:teamEditRev,target_ref:target_ref}:
  {action:teamEditId?'edit':'add',kind:kind,body:body,url:url,target_ref:target_ref,sender_name:senderName};
 if(teamEditId&&!teamAssociationOnly){data.id=teamEditId;data.expected_edit_rev=teamEditRev}
 var b=$('teamSend');b.disabled=true;stageClipState('sending');
 request('POST',teamEndpoint(),data,!LOCAL_MODE,function(ok,j){b.disabled=false;if(!ok||!j.ok){teamInfo('Falha ao salvar: '+(j.error||'sem resposta'),true);stageClipState('error');return}stageClipState('success');if(data.action==='relink')toast('✓ Playback associado ao hino.');if(j.message&&j.message.id){teamNotifyIds.push(j.message.id);teamNotifyIds=teamNotifyIds.slice(-200);teamNoticeReady=true;teamNoticeSave()}teamReset();teamData.revision=-1;teamLoad()})}
function openTeamChat(){if(activeSheet===$('teamSheet')){syncTeamGlassWall();teamUnreadCount=0;teamNoticeBadge();return}if(openSheet('teamSheet')){syncTeamGlassWall();teamUnreadCount=0;teamNoticeBadge();teamData.revision=-1;teamLoad()}}
function teamExtractShared(){try{var u=new URL(window.location.href);var title=u.searchParams.get('shared_title')||'',text=u.searchParams.get('shared_text')||'',url=u.searchParams.get('shared_url')||'';if(!u.searchParams.has('shared_url')&&!u.searchParams.has('shared_text'))return null;u.searchParams.delete('shared_title');u.searchParams.delete('shared_text');u.searchParams.delete('shared_url');history.replaceState(null,'',u.pathname+u.search+u.hash);return {text:[url,text].filter(Boolean).join(' ').slice(0,700),title:title.slice(0,150)}}catch(e){return null}}
teamPendingShare=teamExtractShared();
function teamReadSharedInbox(){
 if(!('indexedDB' in window))return;
 var req=indexedDB.open('stage-share-rc4',1);
 req.onupgradeneeded=function(){if(!req.result.objectStoreNames.contains('inbox'))req.result.createObjectStore('inbox')};
 req.onsuccess=function(){var db=req.result,tx=db.transaction('inbox','readwrite'),store=tx.objectStore('inbox'),get=store.get('pending');
  get.onsuccess=function(){var payload=get.result;if(!payload)return;store.delete('pending');
   if(payload.time&&Date.now()-payload.time>600000){teamInfo('Compartilhamento expirou; compartilhe novamente.',true);return}
   if(payload.error){teamInfo(payload.error==='too_large'?'Arquivo maior que 8 MB. Envie um arquivo menor.':'Falha ao receber o compartilhamento.',true);return}
   teamPendingShare={text:[payload.url,payload.text].filter(Boolean).join(' ').slice(0,700),title:String(payload.title||''),file:payload.file||null};teamOpenShared()};
  tx.oncomplete=tx.onerror=function(){db.close()};
 };req.onerror=function(){teamInfo('Não foi possível recuperar o conteúdo compartilhado.',true)}
}

teamReadSharedInbox();
function teamOpenShared(){if(!teamPendingShare||!tok||!$('app')||$('app').style.display==='none')return;var s=teamPendingShare;teamPendingShare=null;openTeamChat();$('teamKind').value='text';$('teamBody').value=s.text||s.url||'';if(s.file)teamSharedFile=s.file;teamSelectedUpdate();$('teamUrl').value='';teamKindChanged();teamResizeInput();$('teamBody').focus();teamInfo(s.file?'Arquivo recebido pelo Android. Confira e toque em Enviar.':'Compartilhamento recebido. Confira e toque em Enviar.',false)}
if('serviceWorker' in navigator)navigator.serviceWorker.addEventListener('message',function(e){if(e.data&&e.data.type==='stage-shared')teamReadSharedInbox();if(e.data&&e.data.type==='stage-open-team'){if(tok&&$('app').style.display!=='none')openTeamChat();else sessionStorage.setItem('stage_open_team','1')}});
$('openTeam').onclick=openTeamChat;$('churchName').onclick=openTeamChat;$('teamClose').onclick=function(e){e.preventDefault()};
function teamResizeInput(){var inp=$('teamBody');inp.style.height='45px';inp.style.height=Math.min(112,Math.max(45,inp.scrollHeight))+'px'}

// HF5-RC4-HF4: poses interpoladas, corpo flexivel e olhar independente. Sem rede.
var stageClipResetTimer=null;
var stageClipAnimator=createStageClipAnimator($('teamAttach'),$('teamSheet'),$('teamBody'));
function stageClipState(state){
 var clip=$('teamAttach');if(!clip)return;
 state=state||'idle';
 // Avisos nunca interrompem o gesto de envio, mesmo durante uma nova consulta do chat.
 if(state==='notice'&&(teamUploading||clip.getAttribute('data-stage-clip')==='sending'))return;
 if(stageClipResetTimer){clearTimeout(stageClipResetTimer);stageClipResetTimer=null}
 clip.setAttribute('data-stage-clip',state);
 if(stageClipAnimator)stageClipAnimator.play(state);
 if(state!=='idle'&&state!=='sending'){
  var duration={open:1900,picked:1800,success:2300,error:2600,notice:2400}[state]||1800;
  stageClipResetTimer=setTimeout(function(){stageClipResetTimer=null;stageClipState('idle')},duration);
 }
}
function createStageClipAnimator(button,sheet,input){
 if(!button||!window.requestAnimationFrame)return null;
 var rig=button.querySelector('.stageClipRig'),head=button.querySelector('.stageClipHead');
 if(!rig||!head)return null;
 var wires=button.querySelectorAll('.stageClipWire'),pupils=button.querySelectorAll('.stageClipPupil');
 var eyes=button.querySelectorAll('.stageClipEyeOpen'),lids=button.querySelectorAll('.stageClipLid');
 var browL=button.querySelector('.stageClipBrowLeft'),browR=button.querySelector('.stageClipBrowRight'),shadow=button.querySelector('.stageClipShadow');
 var media=window.matchMedia?window.matchMedia('(prefers-reduced-motion: reduce)'):null;
 var reduced=!!(media&&media.matches),raf=0,visible=false,lastFrame=0,current='',start=0;
 var gx=0,gy=0,lookX=0,lookY=0,pointerUntil=0,rect=null,rectTime=0,nextBlink=0,blinkStart=-10000,nextIdle=0,hover=false;
 var keys=['x','y','rot','sx','sy','bend','armX','armY','browL','browR','eyeL','eyeR','gazeX','gazeY'];
 var neutral={x:0,y:0,rot:0,sx:1,sy:1,bend:0,armX:0,armY:0,browL:0,browR:0,eyeL:1,eyeR:1,gazeX:0,gazeY:0};
 function now(){return window.performance&&window.performance.now?window.performance.now():Date.now()}
 function clamp(n,a,b){return Math.max(a,Math.min(b,n))}
 function frame(t,v){var p={t:t};for(var i=0;i<keys.length;i++){var k=keys[i];p[k]=v&&v[k]!=null?v[k]:neutral[k]}return p}
 // Anticipacao, gesto principal e acomodacao. O braco e a ponta livre do proprio arame.
 var poses={
  greet:[frame(0),frame(180,{y:3,sx:1.06,sy:.94,bend:-5}),frame(430,{y:-8,rot:-7,bend:-8,armX:15,armY:-43,browL:-5,browR:-5}),frame(700,{y:-3,rot:5,bend:7,armX:27,armY:-54}),frame(950,{rot:-5,bend:-5,armX:8,armY:-40,eyeR:.08}),frame(1180,{rot:4,bend:5,armX:23,armY:-51}),frame(1460,{y:1,sy:.98,armY:-10}),frame(1700)],
  curious:[frame(0),frame(230,{rot:-5,bend:14,browL:-8,browR:3,gazeX:3}),frame(730,{rot:-3,bend:10,browL:-6,browR:2,gazeX:4,armX:5,armY:-12}),frame(1100)],
  open:[frame(0),frame(190,{y:2,sy:.97,bend:-6,gazeX:3}),frame(480,{rot:6,bend:10,armX:20,armY:-33,browL:-5,browR:-5,gazeX:4,gazeY:-2}),frame(1040,{rot:3,bend:6,armX:18,armY:-30,gazeX:4}),frame(1450)],
  picked:[frame(0),frame(250,{y:-4,bend:6,armX:9,armY:-22,browL:-3,gazeX:2,gazeY:-3}),frame(520,{y:4,sy:.93,rot:4,gazeY:3,eyeL:.7,eyeR:.7}),frame(780,{y:-2,sy:1.02,gazeY:1}),frame(1200)],
  sending:[frame(0,{y:1,bend:3,browL:2,browR:2,gazeX:3,gazeY:4,armX:5,armY:-8}),frame(420,{y:3,sy:.97,bend:7,rot:3,browL:3,browR:3,gazeX:-2,gazeY:4,armX:-5,armY:-1}),frame(840,{y:-1,bend:-3,rot:-2,browL:2,browR:2,gazeX:2,gazeY:2,armX:8,armY:-15}),frame(1260,{y:1,bend:3,browL:2,browR:2,gazeX:3,gazeY:4,armX:5,armY:-8})],
  success:[frame(0),frame(190,{y:6,sx:1.1,sy:.9,bend:-4}),frame(460,{y:-17,sx:.97,sy:1.06,rot:-8,bend:-7,armX:17,armY:-47,browL:-7,browR:-7}),frame(730,{y:-8,rot:7,bend:9,armX:24,armY:-37,eyeR:.06,gazeX:2}),frame(1000,{y:4,sx:1.08,sy:.93,bend:3}),frame(1280,{y:-3,sy:1.02,browL:-2,browR:-2}),frame(1700)],
  error:[frame(0),frame(190,{y:-3,rot:-10,bend:-14,browL:-9,browR:-7,gazeY:-2}),frame(430,{rot:7,bend:11,browL:-5,browR:4,armX:4,armY:-16,gazeX:-4}),frame(700,{rot:-6,bend:-9,browL:-5,browR:4,gazeX:4}),frame(990,{rot:4,bend:6,browL:-5,browR:3,gazeX:-2}),frame(1350,{rot:-2,browL:-4,browR:2,armY:-8}),frame(1900)],
  notice:[frame(0),frame(180,{y:3,sy:.94,gazeY:-5}),frame(440,{y:-8,rot:-5,bend:-8,browL:-8,browR:-8,gazeX:1,gazeY:-5,armX:11,armY:-49}),frame(850,{rot:4,bend:5,gazeX:2,gazeY:-5,armX:20,armY:-44}),frame(1190,{rot:-3,bend:-3,gazeY:-4,armX:9,armY:-36}),frame(1670)],
  peek:[frame(0),frame(450,{rot:-5,bend:-11,browL:-5,browR:2,gazeX:-4,gazeY:-1}),frame(950,{rot:5,bend:10,browL:2,browR:-6,gazeX:4,gazeY:-2}),frame(1450,{y:-3,browL:-3,browR:-3,eyeL:.08,gazeY:-2}),frame(1900)]
 };
 function interpolate(list,t){
  var end=list[list.length-1].t;if(t>=end)return list[list.length-1];
  for(var i=1;i<list.length;i++)if(t<=list[i].t){var a=list[i-1],b=list[i],u=clamp((t-a.t)/(b.t-a.t),0,1),p={};u=u*u*(3-2*u);for(var j=0;j<keys.length;j++){var k=keys[j];p[k]=a[k]+(b[k]-a[k])*u}return p}
  return neutral;
 }
 function number(n){return Math.round(n*100)/100}
 function render(p,t,dt){
  var blink=1;
  if(!reduced){
   if(t>=nextBlink){blinkStart=t;nextBlink=t+3400+Math.random()*4200}
   var bt=t-blinkStart;if(bt>=0&&bt<180)blink=1-.97*Math.sin(Math.PI*bt/180);
  }
  var targetX=t<pointerUntil?lookX:p.gazeX,targetY=t<pointerUntil?lookY:p.gazeY;
  var follow=reduced?1:1-Math.exp(-dt/85);gx+=(targetX-gx)*follow;gy+=(targetY-gy)*follow;
  var breath=reduced?0:Math.sin(t/1150)*.65,bend=p.bend+breath;
  rig.setAttribute('transform','translate('+number(60+p.x)+' '+number(156+p.y)+') rotate('+number(p.rot)+') scale('+number(p.sx)+' '+number(p.sy)+') translate(-60 -156)');
  // Deforma os pontos do arame e a ponta livre; nao apenas a imagem inteira.
  function point(x,y,w){var f=clamp((156-y)/145,0,1);return number(x+bend*f*f+p.armX*(w||0))+' '+number(y+p.armY*(w||0))}
  var d='M'+point(86,98,1)+' C'+point(75,119,.35)+' '+point(77,145,.08)+' '+point(62,156)+' C'+point(47,169)+' '+point(28,157)+' '+point(27,138)+' C'+point(24,112)+' '+point(26,83)+' '+point(34,56)+' L'+point(43,27)+' C'+point(48,9)+' '+point(65,6)+' '+point(78,17)+' C'+point(91,29)+' '+point(84,47)+' '+point(80,62)+' L'+point(62,123)+' C'+point(57,140)+' '+point(43,141)+' '+point(40,128)+' C'+point(36,114)+' '+point(42,91)+' '+point(47,76);
  for(var i=0;i<wires.length;i++)wires[i].setAttribute('d',d);
  head.setAttribute('transform','translate('+number(bend*.42)+' '+number(breath*.25)+') rotate('+number(-bend*.1)+' 54 69)');
  for(var j=0;j<eyes.length;j++){
   var openness=clamp((j?p.eyeR:p.eyeL)*blink,.035,1);
   eyes[j].setAttribute('transform','scale(1 '+number(openness)+')');
   lids[j].setAttribute('opacity',openness<.2?'1':'0');
   pupils[j].setAttribute('transform','translate('+number(clamp(gx,-4,4))+' '+number(clamp(gy,-5,5))+')');
  }
  browL.setAttribute('transform','translate(0 '+number(p.browL)+') rotate('+number(p.browL*.7)+' 34 39)');
  browR.setAttribute('transform','translate(0 '+number(p.browR)+') rotate('+number(-p.browR*.7)+' 73 51)');
  shadow.setAttribute('rx',number(29+Math.min(0,p.y)*.48));shadow.setAttribute('opacity',number(.35+Math.min(0,p.y)*.009));
 }
 function restPose(t){
  if(reduced)return neutral;
  var p=frame(0),typing=document.activeElement===input;
  p.bend=typing?7+Math.sin(t/650)*1.2:Math.sin(t/1700)*1.5;
  p.y=Math.sin(t/1050)*.8;p.rot=typing?2:Math.sin(t/1800)*.8;
  if(typing){p.gazeX=4;p.gazeY=1+Math.sin(t/900);p.browL=-2;p.browR=-1}
  return p;
 }
 function tick(t){
  raf=0;if(!visible||reduced)return;
  var dt=t-lastFrame;if(dt<32){raf=window.requestAnimationFrame(tick);return}lastFrame=t;
  var elapsed=t-start,p=restPose(t),list=poses[current];
  if(list){
   var duration=list[list.length-1].t;
   if(current==='sending')elapsed%=duration;
   if(elapsed<=duration)p=interpolate(list,elapsed);
   else{current='';button.setAttribute('data-stage-gesture','idle')}
  }
  if(!current&&t>nextIdle&&t>pointerUntil&&!hover&&document.activeElement!==input&&button.getAttribute('data-stage-clip')==='idle'){
   current='peek';start=t;nextIdle=t+11000+Math.random()*7000;button.setAttribute('data-stage-gesture','peek');
  }
  render(p,t,Math.min(dt,150));raf=window.requestAnimationFrame(tick);
 }
 function play(name){
  var state=button.getAttribute('data-stage-clip');
  if((name==='curious'||name==='greet')&&state!=='idle')return;
  current=poses[name]?name:'';start=now();nextIdle=start+11000+Math.random()*7000;
  button.setAttribute('data-stage-gesture',current||'idle');
  if(reduced)render(neutral,start,100);
  sync();
 }
 function sync(){
  var show=sheet.style.display!=='none'&&sheet.style.display!==''&&!document.hidden;
  button.setAttribute('data-stage-paused',show?'false':'true');
  if(!show){visible=false;if(raf)window.cancelAnimationFrame(raf);raf=0;return}
  if(!visible){visible=true;rect=null;var t=now();lastFrame=t;nextBlink=t+2200;nextIdle=t+12000;
   var state=button.getAttribute('data-stage-clip');
   if(state==='idle'){current='greet';start=t;button.setAttribute('data-stage-gesture','greet')}
  }
  if(reduced){if(raf)window.cancelAnimationFrame(raf);raf=0;render(neutral,now(),100);return}
  if(!raf)raf=window.requestAnimationFrame(tick);
 }
 function follow(x,y){
  if(!visible||reduced)return;var t=now();
  if(!rect||t-rectTime>220){rect=button.getBoundingClientRect();rectTime=t}
  lookX=clamp((x-rect.left-rect.width/2)/(rect.width*1.1),-1,1)*4;
  lookY=clamp((y-rect.top-rect.height*.38)/(rect.height*1.2),-1,1)*5;pointerUntil=t+1700;
 }
 sheet.addEventListener('mousemove',function(e){follow(e.clientX,e.clientY)},false);
 sheet.addEventListener('touchstart',function(e){if(e.touches.length===1)follow(e.touches[0].clientX,e.touches[0].clientY)},false);
 sheet.addEventListener('scroll',function(){rect=null},true);
 button.addEventListener('mouseenter',function(){hover=true;play('curious')},false);
 button.addEventListener('mouseleave',function(){hover=false;pointerUntil=0},false);
 button.addEventListener('focus',function(){play('curious')},false);
 input.addEventListener('focus',function(){pointerUntil=0;nextIdle=now()+14000;sync()},false);
 input.addEventListener('input',function(){pointerUntil=0;nextIdle=now()+14000},false);
 window.addEventListener('resize',function(){rect=null},false);
 document.addEventListener('visibilitychange',sync,false);
 function preference(e){reduced=!!e.matches;pointerUntil=0;gx=gy=0;sync()}
 if(media){if(media.addEventListener)media.addEventListener('change',preference);else if(media.addListener)media.addListener(preference)}
 render(neutral,now(),100);sync();return {play:play,sync:sync};
}

function teamSelectedUpdate(){var f=teamSharedFile||($('teamFileInput').files&&$('teamFileInput').files[0]);$('teamSelectedFile').hidden=!f;
 if(f){$('teamSelectedName').textContent='📎 '+f.name+' · '+teamFileSize(f.size)+' · Toque em Enviar para compartilhar';$('teamSend').title='Enviar arquivo';}
 else $('teamSend').title='Enviar mensagem ou link';}
$('teamComposeToggle').onclick=function(){if(teamEditId){teamReset();return}teamComposerOpen($('teamComposer').style.display==='none')};
$('teamCancelEdit').onclick=function(){if(teamEditId)teamReset();else teamComposerOpen(false)};
$('teamAttach').onclick=function(){stageClipState('open');$('teamFileInput').click()};
$('teamFileInput').onchange=function(){teamSharedFile=null;teamSelectedUpdate();if(this.files&&this.files.length)stageClipState('picked')};
$('teamFileClear').onclick=function(){$('teamFileInput').value='';teamSharedFile=null;teamSelectedUpdate()};
$('teamSend').onclick=teamSend;$('teamFileSend').onclick=teamFileUpload;$('teamKind').onchange=teamKindChanged;
$('teamBody').addEventListener('input',function(){teamKindChanged();teamResizeInput()});
$('teamBody').addEventListener('keydown',function(e){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();teamSend()}});
teamKindChanged();teamResizeInput();teamSelectedUpdate();
enableSwipe($('teamSheet'),true);setInterval(function(){if(activeSheet===$('teamSheet'))teamLoad();teamOpenShared()},1800);setInterval(function(){if(activeSheet!==$('teamSheet')&&tok)teamLoad()},7000);setInterval(function(){if(tok&&$('app').style.display!=='none'&&sessionStorage.getItem('stage_open_team')==='1'){sessionStorage.removeItem('stage_open_team');openTeamChat()}},1000);
// HF15: move receiver node out of Chat/Links BEFORE loading iframe. This does not change routes, commands or settings.
try{document.body.appendChild($('teamPlaybackInline'))}catch(e){}
// HF8: sessionStorage remembers consent across reloads of THIS tab only; no autoplay.
try{if((!roleBox||!roleSecret(false))&&localStorage.getItem(teamPlaybackKey)==='1'&&teamPlaybackAuthorized()){teamPlaybackSet(true)}}catch(e){}

setStrobe('alert','strobeAlert');setStrobe('vehicle','strobeVehicle');setStrobe('message','strobeMessage');loadDrafts();loadPendingOps();render();resetWorshipFlow(false);bootAuth();monitorLocalToPublic();setInterval(status,2500);setInterval(function(){if(tok)loadConfig()},5000);setInterval(function(){if(tok)pollSharedDrafts(false)},1200);setInterval(probePublicReturn,5000);try{if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw-hf5.js',{updateViaCache:'none'})}catch(e){}
})();
</script></body></html>'''

MANIFEST = json.dumps({
    "id": "/stage-companion-pwa",
    "name": "AD Madureira",
    "short_name": "AD Madureira",
    "start_url": "/?r=186hf5",
    "scope": "/",
    "display": "standalone",
    "display_override": ["standalone", "fullscreen"],
    "share_target": {"action": "/share-target", "method": "POST",
                     "enctype": "multipart/form-data",
                     "params": {"title": "shared_title", "text": "shared_text", "url": "shared_url",
                                "files": [{"name": "shared_files", "accept": ["image/*", "video/*", "audio/*", "application/pdf", "*/*"]}]}},
    "background_color": "#111827",
    "theme_color": "#111827",
    "icons": [
        {"src": "/icon-hf5-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icon-hf5-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/icon-hf5-maskable-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
        {"src": "/icon-hf5-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}
    ],
}, ensure_ascii=False)

ICON_192 = base64.b64decode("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")
ICON_512 = base64.b64decode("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")
ICON_MASKABLE_192 = base64.b64decode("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")
ICON_MASKABLE_512 = base64.b64decode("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")

SW = "const SC_VERSION='r18.6-rp1-hf5-rc4-hf4-clipe';\nself.addEventListener('install',e=>self.skipWaiting());\nself.addEventListener('activate',e=>e.waitUntil((async()=>{for(const k of await caches.keys())await caches.delete(k);await self.clients.claim()})()));\nfunction inbox(){return new Promise((resolve,reject)=>{const r=indexedDB.open('stage-share-rc4',1);r.onupgradeneeded=()=>{if(!r.result.objectStoreNames.contains('inbox'))r.result.createObjectStore('inbox')};r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)})}\nself.addEventListener('fetch',event=>{const req=event.request;if(req.method!=='POST'||new URL(req.url).pathname!=='/share-target')return;\n event.respondWith((async()=>{try{const form=await req.formData(),file=form.get('shared_files');let payload={time:Date.now(),title:String(form.get('shared_title')||''),text:String(form.get('shared_text')||''),url:String(form.get('shared_url')||'')};\n if(file&&typeof file.size==='number'&&file.size){if(file.size>8*1024*1024)payload.error='too_large';else payload.file=file}\n const db=await inbox();await new Promise((res,rej)=>{const tx=db.transaction('inbox','readwrite');tx.objectStore('inbox').put(payload,'pending');tx.oncomplete=res;tx.onerror=()=>rej(tx.error)});db.close();\n const clients=await self.clients.matchAll({type:'window',includeUncontrolled:true});for(const c of clients)c.postMessage({type:'stage-shared'});\n return Response.redirect('/?share_pending=1',303)\n }catch(e){return Response.redirect('/?share_error=1',303)}})())\n});\nself.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil((async()=>{const all=await self.clients.matchAll({type:'window',includeUncontrolled:true});for(const c of all){if(new URL(c.url).origin===self.location.origin){await c.focus();c.postMessage({type:'stage-open-team'});return}}await self.clients.openWindow('/?open_team=1')})())});\n"

# HF12: administrative OTA is deliberately separated from QR/PWA sessions.
# Only a valid PC administrator token may trigger the vetted, hash-checking updater.
AUTO_UPDATER = Path(os.environ.get('HOME', str(BASE))) / 'stage-auto-update' / 'stage-auto-update.sh'
AUTO_HOME = AUTO_UPDATER.parent
AUTO_MANIFEST = AUTO_HOME / 'channel.json'
AUTO_LOG = AUTO_HOME / 'updater.log'
AUTO_LAUNCH_LOCK = threading.Lock()
AUTO_START_AT = [0.0]
AUTO_CHECK_AT = [0.0]

def auto_state():
    state = {'ok': True, 'installed_version':'desconhecida', 'available_version':None,
             'update_available':False, 'installer_ready':AUTO_UPDATER.is_file(), 'running': False,
             'last_log':'', 'error':''}
    try:
        current = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        data = json.loads(AUTO_MANIFEST.read_text(encoding='utf-8')) if AUTO_MANIFEST.is_file() else {}
        known = {
           '315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5':'HF10',
           '686d5079bf3267f662c0c80f889a0dd9dceb6b9e8c822ec2c174ffa31c657243':'HF11'
        }
        state['installed_version'] = known.get(current, 'SHA '+current[:12])
        expected = str(data.get('sha256') or '')
        previous = str(data.get('previous_sha256') or '')
        state['available_version'] = str(data.get('version') or 'Não consultada')
        state['update_available'] = bool(expected and previous == current and expected != current and data.get('enabled') is True)
        if expected == current:
            state['installed_version'] = state['available_version']
        state['running'] = (AUTO_HOME / 'update.lock').is_dir()
        if AUTO_LOG.is_file():
            tail = AUTO_LOG.read_text(encoding='utf-8',errors='replace').splitlines()[-12:]
            state['last_log'] = next((line[-220:] for line in reversed(tail) if ']' in line), '')
    except (OSError, ValueError, TypeError):
        state['error'] = 'Estado OTA temporariamente indisponível'
    return state

def auto_launch():
    if not AUTO_UPDATER.is_file() or not (AUTO_HOME / 'channel.json').is_file():
        raise RuntimeError('updater_not_installed')
    with AUTO_LAUNCH_LOCK:
        if (AUTO_HOME / 'update.lock').is_dir() or time.time() - AUTO_START_AT[0] < 45:
            raise RuntimeError('update_already_running')
        AUTO_START_AT[0] = time.time()
        with (AUTO_HOME / 'manual-install.log').open('ab') as log:
            proc = subprocess.Popen(['bash',str(AUTO_UPDATER),'--apply-now'],
                                    cwd=str(AUTO_HOME),stdin=subprocess.DEVNULL,
                                    stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
                                    close_fds=True)
        return proc.pid

class H(BaseHTTPRequestHandler):
    def common(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def jout(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.common()
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def textout(self, body, ctype, code=200):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.common()
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def bytesout(self, body, ctype, code=200, cache=False):
        body = body or b""
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if cache:
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("X-Content-Type-Options", "nosniff")
        else:
            self.common()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def rjson(self, max_bytes=65536):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > max_bytes:
                return None
            return json.loads((self.rfile.read(n) if n else b"{}").decode("utf-8"))
        except Exception:
            return None

    def pwa(self):
        return sess(self.headers)

    def pcauth(self):
        return hmac.compare_digest(self.headers.get("X-PC-Token", ""), PC_TOKEN)

    def do_POST(self):
        global last_pc, pc_name, next_id, last_command, processed_total, completions
        p = urlparse(self.path).path
        if p == '/api/pwa/pc2-role-device':
            if not ROLE_CARDS_ENABLED: self.jout({'ok':False,'error':'role_enrollment_disabled'},404);return
            if not self.pwa(): self.jout({'ok':False,'error':'unauthorized'},401);return
            result,status=role_browser(self.rjson(4096))
            self.jout(result,status);return
        # PLAYBACK-HF12: operator commands, pairing, receiver acknowledgements.
        if p == '/api/pc/playback':
            if not self.pcauth(): self.jout({'ok': False, 'error': 'unauthorized'}, 401); return
            data = self.rjson(4096) or {}
            action = data.get('action')
            if action in ('pair', 'pair_receiver'):
                with PLAY_LOCK, REMOTE_LOCK:
                    code = '%06d' % secrets.randbelow(1000000)
                    while code == REMOTE_PAIR['code']:
                        code = '%06d' % secrets.randbelow(1000000)
                    PLAY.update({'pair_code': code, 'pair_expires': time.time() + 600,
                                 'detail': 'Novo código de pareamento solicitado'})
                    play_save()
                self.jout({'ok': True, 'code': code, 'expires_seconds': 600, 'player_url': '/playback', 'role': 'playback_receiver'}); return
            if action == 'pair_remote':
                with PLAY_LOCK, REMOTE_LOCK:
                    REMOTE_PAIR['code'] = '%06d' % secrets.randbelow(1000000)
                    while REMOTE_PAIR['code'] == PLAY['pair_code']:
                        REMOTE_PAIR['code'] = '%06d' % secrets.randbelow(1000000)
                    REMOTE_PAIR['expires'] = time.time() + 600
                    code = REMOTE_PAIR['code']
                self.jout({'ok': True, 'code': code, 'expires_seconds': 600,
                           'role': 'remote_controller', 'receiver_unchanged': True}); return
            if action != 'control': self.jout({'ok': False, 'error': 'invalid_action'}, 400); return
            cmd = str(data.get('command') or '')
            if cmd not in ('play', 'pause', 'stop', 'forward', 'back', 'restart'):
                self.jout({'ok': False, 'error': 'invalid_command'}, 400); return
            medium = data.get('media') if isinstance(data.get('media'), dict) else None
            if medium:
                kind = str(medium.get('kind') or '')
                url = str(medium.get('url') or '')
                sha = str(medium.get('sha') or '')
                if kind == 'youtube' and not (play_valid_url(url) and play_is_youtube_url(url)):
                    self.jout({'ok': False, 'error': 'invalid_youtube_url'}, 400); return
                if kind == 'url' and not play_valid_url(url):
                    self.jout({'ok': False, 'error': 'invalid_url'}, 400); return
                if kind == 'file':
                    if not re.fullmatch('[a-f0-9]{64}', sha):
                        self.jout({'ok': False, 'error': 'invalid_sha'}, 400); return
                    with LOCK:
                        info = TEAM_FILES['entries'].get(sha, {})
                    if not info.get('stored_on_samsung') or int(info.get('expires_at') or 0) <= time.time() or not str(info.get('mime') or '').startswith(('video/', 'audio/')):
                        self.jout({'ok': False, 'error': 'media_unavailable_on_samsung'}, 409); return
                if kind not in ('youtube', 'url', 'file'):
                    self.jout({'ok': False, 'error': 'unsupported_media'}, 400); return
                medium = {'kind': kind, 'url': url if kind != 'file' else '', 'sha': sha if kind == 'file' else '', 'mime': str(info.get('mime') or '') if kind == 'file' else ''}
            result, http = play_dispatch(cmd, medium)
            self.jout(result, http); return
        if p == '/api/playback/local-control':
            if not play_authorized(self.headers):
                self.jout({'ok': False, 'error': 'unauthorized'}, 401); return
            data = self.rjson(4096) or {}
            command = str(data.get('command') or '')
            if command not in ('play', 'pause', 'stop', 'restart'):
                self.jout({'ok': False, 'error': 'invalid_command'}, 400); return
            media = data.get('media') if isinstance(data.get('media'), dict) else None
            if media is not None:
                kind = str(media.get('kind') or '')
                url = str(media.get('url') or '')
                if kind != 'youtube' or not play_valid_url(url) or not play_is_youtube_url(url):
                    self.jout({'ok': False, 'error': 'invalid_media'}, 400); return
                media = {'kind': 'youtube', 'url': url, 'sha': ''}
            result, http = play_dispatch(command, media, self.headers)
            self.jout(result, http); return
        if p == '/api/playback/remote-unpair':
            if not remote_authorized(self.headers):
                self.jout({'ok': False, 'error': 'unauthorized'}, 401); return
            token = str(self.headers.get('X-Remote-Token') or '')
            with REMOTE_LOCK:
                REMOTE_CONTROLLERS.pop(hashlib.sha256(token.encode()).hexdigest(), None)
                remote_save()
            self.jout({'ok': True, 'unpaired': True}); return
        if p == '/api/playback/remote-pair':
            d = self.rjson(1024) or {}
            code = str(d.get('code') or '')
            name = str(d.get('name') or 'Controle remoto').strip()[:48] or 'Controle remoto'
            addr = 'remote:' + self.client_address[0]
            with REMOTE_LOCK:
                moment = time.time()
                recent = [x for x in PLAY_ATTEMPTS.get(addr, []) if moment-x < 300]
                if len(recent) >= 8:
                    self.jout({'ok': False, 'error': 'rate_limited'}, 429); return
                recent.append(moment); PLAY_ATTEMPTS[addr] = recent
                if (not re.fullmatch('[0-9]{6}', code) or not REMOTE_PAIR['code']
                    or moment >= REMOTE_PAIR['expires'] or not hmac.compare_digest(code, REMOTE_PAIR['code'])):
                    self.jout({'ok': False, 'error': 'invalid_pair_code'}, 401); return
                if len(REMOTE_CONTROLLERS) >= 12:
                    self.jout({'ok': False, 'error': 'controller_limit'}, 409); return
                token = secrets.token_urlsafe(32)
                REMOTE_CONTROLLERS[hashlib.sha256(token.encode()).hexdigest()] = {
                    'name': name, 'created': int(moment), 'seen': moment}
                REMOTE_PAIR.update({'code': '', 'expires': 0})
                PLAY_ATTEMPTS.pop(addr, None)
                remote_save()
            self.jout({'ok': True, 'token': token, 'role': 'remote_controller'}); return
        if p == '/api/playback/remote-control':
            if not remote_authorized(self.headers):
                self.jout({'ok': False, 'error': 'unauthorized'}, 401); return
            data = self.rjson(4096) or {}
            command = str(data.get('command') or '')
            if command not in ('play', 'pause', 'stop', 'restart'):
                self.jout({'ok': False, 'error': 'invalid_command'}, 400); return
            media = data.get('media') if isinstance(data.get('media'), dict) else None
            if media is not None:
                kind = str(media.get('kind') or '')
                url = str(media.get('url') or '')
                if kind != 'youtube' or not play_valid_url(url) or not play_is_youtube_url(url):
                    self.jout({'ok': False, 'error': 'invalid_media'}, 400); return
                media = {'kind': 'youtube', 'url': url, 'sha': ''}
            result, http = play_dispatch(command, media)
            self.jout(result, http); return
        if p == '/api/playback/pair':
            data = self.rjson(1024) or {}
            code = str(data.get('code') or '')
            addr = self.client_address[0]
            with PLAY_LOCK:
                pair_now = time.time()
                recent = [x for x in PLAY_ATTEMPTS.get(addr, []) if pair_now-x < 300]
                if len(recent) >= 8:
                    self.jout({'ok': False, 'error': 'rate_limited'}, 429); return
                recent.append(pair_now); PLAY_ATTEMPTS[addr] = recent
                if not re.fullmatch('[0-9]{6}', code) or not PLAY['pair_code'] or pair_now > PLAY['pair_expires'] or not hmac.compare_digest(code, PLAY['pair_code']):
                    self.jout({'ok': False, 'error': 'invalid_pair_code'}, 401); return
                if len(PLAY_RECEIVERS) >= PLAY_MAX_RECEIVERS:
                    self.jout({'ok':False,'error':'receiver_limit'},409); return
                token=secrets.token_urlsafe(32)
                name=str(data.get('name') or '').strip()[:48] or f'Playback {len(PLAY_RECEIVERS)+1}'
                rid=secrets.token_hex(8)
                PLAY_RECEIVERS[hashlib.sha256(token.encode('utf-8')).hexdigest()] = {
                    'id':rid,'name':name,'seen':pair_now,'skip_seq':PLAY['seq'],'received_seq':0,'ack':None}
                PLAY.update({'pair_code':'','pair_expires':0})
                PLAY_ATTEMPTS.pop(addr,None)
                play_save()
            self.jout({'ok':True,'token':token,'name':name,'receiver_id':rid}); return
        if p == '/api/playback/local-deactivate':
            with PLAY_LOCK:
                r=play_receiver(self.headers)
                if r is None: self.jout({'ok':False,'error':'unauthorized'},401); return
                for key, v in list(PLAY_RECEIVERS.items()):
                    if v is r: del PLAY_RECEIVERS[key]; break
                play_save()
            self.jout({'ok':True,'deactivated':True}); return
        if p == '/api/playback/hello':
            with PLAY_LOCK:
                r=play_receiver(self.headers)
                if r is None: self.jout({'ok':False,'error':'unauthorized'},401); return
                r.update({'seen':time.time(),'skip_seq':PLAY['seq']})
            self.jout({'ok':True,'paired':True,'status':'pronto','server_now_ms':int(time.time()*1000)}); return
        if p == '/api/playback/ack':
            data=self.rjson(1024) or {}
            try: seq=int(data.get('seq',-1))
            except (ValueError,TypeError): seq=-1
            status=str(data.get('status') or '')
            if status not in ('reproduzindo','pausado','erro','pronto'):
                self.jout({'ok':False,'error':'invalid_status'},400); return
            with PLAY_LOCK:
                r=play_receiver(self.headers)
                if r is None: self.jout({'ok':False,'error':'unauthorized'},401); return
                cmd=PLAY['command'] or {}
                if seq!=PLAY['seq'] or r['id'] not in cmd.get('targets',()) or r['received_seq']!=seq or r['skip_seq']>=seq:
                    self.jout({'ok':False,'error':'stale_ack'},409); return
                detail=str(data.get('detail') or '')[:180]
                if cmd.get('command')=='stop' and status=='pausado' and (detail=='stop' or detail=='stop_sem_midia_ativa'):
                    status='pronto'
                if not r['ack'] or r['ack']['seq']!=seq:
                    r['ack']={'seq':seq,'status':status,'detail':detail}
                    r.pop('runtime_status', None)
                elif status=='pausado' and detail=='fim_da_midia' and r['ack']['status']=='reproduzindo':
                    # Keep the original command receipt; only the live state has changed.
                    r['runtime_status']='pausado'
                r['seen']=time.time()
            self.jout({'ok':True}); return
        if p == "/api/pwa/team-files/chunk":
            if not self.pwa(): self.jout({"ok": False, "error": "unauthorized"}, 401); return
            team_file_chunk(self)
            return
        if p == "/api/pwa/team-files/upload":
            if not self.pwa():
                self.jout({"ok": False, "error": "unauthorized"}, 401); return
            try: team_file_upload(self)
            except (ValueError, TypeError): self.jout({"ok": False, "error": "invalid_length"}, 400)
            return
        if p == "/api/pc/team-files/ack":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401); return
            data = self.rjson(2048)
            sha = team_file_hash(data.get("sha256") if isinstance(data, dict) else "")
            if not sha: self.jout({"ok": False, "error": "invalid_sha"}, 400); return
            with LOCK:
                info = TEAM_FILES["entries"].get(sha)
                if not info: self.jout({"ok": False, "error": "unknown_file"}, 404); return
                if not info.get("stored_on_pc"):
                    info["stored_on_pc"] = True
                    old_chat = team_rollback_copy()
                    TEAM_CHAT["revision"] += 1  # atualiza disponibilidade na PWA
                    if not team_commit(old_chat):
                        # team_commit ja restaura a revisao anterior.
                        self.jout({"ok": False, "error": "chat_save_failed"}, 500); return
                    try: team_files_save()
                    except OSError:
                        self.jout({"ok": False, "error": "file_index_save_failed"}, 500); return
            self.jout({"ok": True, "sha256": sha})
            return
        if p == "/api/pc/team-files/publish":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401); return
            data = self.rjson(4096)
            if not isinstance(data, dict): self.jout({"ok": False, "error": "invalid_payload"}, 400); return
            with LOCK:
                info, err = team_file_announce(team_file_hash(data.get("sha256")), data.get("name"),
                                               data.get("mime"), data.get("size"), "pc")
            self.jout({"ok": not bool(err), "error": err, "message": info}, 400 if err else 200)
            return
        if p in ("/api/pwa/team-chat", "/api/pc/team-chat"):
            is_pwa = p.startswith("/api/pwa/")
            if not (self.pwa() if is_pwa else self.pcauth()):
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson(16384)
            operation = d.get("action", "add") if isinstance(d, dict) else ""
            if operation in ('pc2_roles_list','pc2_roles_set'):
                if is_pwa: self.jout({'ok':False,'error':'operator_only'},403);return
                result,status=role_operator(d)
                # The existing Windows bridge exposes this request as JSON.
                self.jout(result,200);return
            if operation == "clear" and is_pwa:
                self.jout({"ok": False, "error": "operator_only"}, 403)
                return
            with LOCK:
                if operation == "add":
                    entry, err = team_add(d, "Recepcao" if is_pwa else "Operador", team_owner_hash(self.headers.get("X-Stage-Device-Secret", "")) if is_pwa else "")
                elif operation == "edit":
                    entry, err = team_edit(d, is_operator=not is_pwa,
                                           owner_hash=team_owner_hash(self.headers.get('X-Stage-Device-Secret', '')) if is_pwa else '')
                elif operation == "relink":
                    entry, err = team_relink(d)
                elif operation == "delete":
                    entry, err = team_delete_own(d, team_owner_hash(self.headers.get("X-Stage-Device-Secret", "")) if is_pwa else "", is_operator=not is_pwa)
                elif operation == "clear":
                    entry, err = team_clear_history(d)
                else:
                    entry, err = None, "invalid_operation"
                revision = TEAM_CHAT["revision"]
            if err:
                code = 409 if err in ("song_not_unique_or_missing", "playback_already_linked",
                                      "edit_conflict", "revision_conflict") else (
                    403 if err in ("operator_only_message", "operator_only", "not_message_owner") else 400)
                self.jout({"ok": False, "error": err}, code)
                return
            self.jout({"ok": True, "message": entry, "revision": revision})
            return

        if p == "/api/auth/invite":
            d = self.rjson() or {}
            invite = str(d.get("invite", ""))
            if not hmac.compare_digest(invite, INVITE_TOKEN):
                self.jout({"ok": False, "error": "invalid_invite"}, 401)
                return
            token = make_session()
            self.jout({"ok": True, "token": token, "expires_in": PERSIST_TTL, "remember_days": REMEMBER_DAYS})
            return

        if p == "/api/auth/pwa":
            ip = self.client_address[0]
            with LOCK:
                if limited(ip):
                    self.jout({"ok": False, "error": "rate_limited"}, 429)
                    return
                d = self.rjson() or {}
                code = str(d.get("code", ""))
                if not hmac.compare_digest(code, PWA_CODE):
                    fail(ip)
                    self.jout({"ok": False, "error": "invalid_code"}, 401)
                    return
                token = make_session()
            self.jout({"ok": True, "token": token, "expires_in": PERSIST_TTL, "remember_days": REMEMBER_DAYS})
            return

        if p == "/api/pc/heartbeat":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson() or {}
            name = clean(d.get("name"), 80) or "PC S-Present"
            cid = _client_id(d.get("client_id"))
            modern = bool(cid)
            if not cid:
                cid = "legacy:" + hashlib.sha256(name.lower().encode("utf-8")).hexdigest()[:20]
            with LOCK:
                last_pc = time.time()
                pc_name = name
                lan_host = _safe_lan_host(d.get("lan_host", ""))
                try:
                    lan_port = int(d.get("lan_port", 8090) or 8090)
                except Exception:
                    lan_port = 8090
                if lan_port < 1 or lan_port > 65535:
                    lan_port = 8090
                clients[cid] = {
                    "name": name, "last_seen": time.time(), "modern": modern,
                    "version": clean(d.get("client_version"), 32),
                    "lan_host": lan_host, "lan_port": lan_port,
                }
                try:
                    reported_revision = max(0, int(d.get("replica_revision", 0)))
                except Exception:
                    reported_revision = 0
                if modern and ("replica_revision" in d or "replica_status" in d or "replica_event_id" in d):
                    acks = replica_state.setdefault("acks", {})
                    previous = acks.get(cid, {}) if isinstance(acks.get(cid, {}), dict) else {}
                    acks[cid] = {
                        "revision": reported_revision,
                        "event_id": clean(d.get("replica_event_id"), 96) or clean(previous.get("event_id"), 96),
                        "status": clean(d.get("replica_status"), 32) or clean(previous.get("status"), 32) or "heartbeat",
                        "name": name,
                        "updated_at": now(),
                    }
                    replica_state["updated_at"] = now()
                    save_replica_state()
                server_revision = int(replica_state.get("revision", 0) or 0)
            self.jout({"ok": True, "client_id": cid, "pc_count": len(active_clients()), "replica_phase": REPLICA_PHASE, "replica_revision": server_revision, "replica_apply_enabled": False, "replica_control_api": True, "admin_restart_stage": True})
            return

        if p == "/api/replica/ack":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson() or {}
            cid = _client_id(d.get("client_id"))
            if not cid:
                self.jout({"ok": False, "error": "client_id_required"}, 400)
                return
            try:
                revision = max(0, int(d.get("revision", 0)))
            except Exception:
                self.jout({"ok": False, "error": "revision_invalid"}, 400)
                return
            with LOCK:
                info = active_clients().get(cid, {})
                replica_state.setdefault("acks", {})[cid] = {
                    "revision": revision,
                    "event_id": clean(d.get("event_id"), 96),
                    "status": clean(d.get("status"), 32) or "applied",
                    "name": clean(info.get("name"), 80) or clean(d.get("name"), 80),
                    "updated_at": now(),
                }
                replica_state["updated_at"] = now()
                save_replica_state()
                snap = replica_status_snapshot(cid)
            self.jout(snap)
            return


        if p == "/api/replica/resync":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson() or {}
            cid = _client_id(d.get("client_id"))
            if not cid:
                self.jout({"ok": False, "error": "client_id_required"}, 400)
                return
            with LOCK:
                info = active_clients().get(cid, {})
                previous = replica_state.setdefault("acks", {}).get(cid, {})
                replica_state["acks"][cid] = {
                    "revision": max(0, int(previous.get("revision", 0) or 0)),
                    "event_id": clean(previous.get("event_id"), 96),
                    "status": "resync_requested",
                    "name": clean(info.get("name"), 80) or clean(d.get("name"), 80),
                    "updated_at": now(),
                }
                replica_state["updated_at"] = now()
                save_replica_state()
                snap = replica_status_snapshot(cid)
                snap.update(replica_shared_versions())
                snap["resync_requested"] = True
            self.jout(snap)
            return

        if p == '/api/admin/install-update':
            if not self.pcauth():
                self.jout({'ok':False,'error':'unauthorized'},401);return
            d = self.rjson(2048) or {}
            if d.get('confirm') != 'INSTALL_STAGE_UPDATE':
                self.jout({'ok':False,'error':'confirmation_required'},400);return
            state = auto_state()
            if not state['update_available'] or str(d.get('expected_version') or '') != state['available_version']:
                self.jout({'ok':False,'error':'update_not_verified_or_version_changed'},409);return
            try: pid=auto_launch()
            except (OSError,RuntimeError) as e:
                self.jout({'ok':False,'error':str(e)[:80]},409);return
            self.jout({'ok':True,'accepted':True,'installer_pid':pid,'version':state['available_version']});return
        if p == "/api/admin/restart-stage":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson() or {}
            if clean(d.get("confirm"), 64) != "RESTART_STAGE_COMPANION":
                self.jout({"ok": False, "error": "confirmation_required"}, 400)
                return
            try:
                log_path = schedule_stage_restart()
            except Exception as e:
                self.jout({"ok": False, "error": "restart_unavailable", "message": clean(str(e), 180)}, 503)
                return
            self.jout({"ok": True, "restart_accepted": True, "restart_in_seconds": 1, "log": log_path})
            return

        if p == "/api/pc/background":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            try:
                n = int(self.headers.get("Content-Length", 0))
            except Exception:
                n = -1
            if n < 0 or n > 950000:
                self.jout({"ok": False, "error": "background_too_large"}, 413)
                return
            try:
                with LOCK:
                    if n == 0:
                        clear_background()
                        save_public_config(PUBLIC_CFG)
                        self.jout({"ok": True, "cleared": True})
                        return
                    data = self.rfile.read(n)
                    meta = save_background(data, self.headers.get("Content-Type", ""), self.headers.get("X-Background-SHA256", ""))
                    save_public_config(PUBLIC_CFG)
                self.jout({"ok": True, "sha256": meta["sha256"], "size": meta["size"], "url": PUBLIC_CFG.get("backgroundUrl", "")})
            except ValueError as e:
                code = 413 if str(e) == "background_too_large" else 400
                self.jout({"ok": False, "error": str(e)}, code)
            except Exception as e:
                self.jout({"ok": False, "error": "background_save_failed", "detail": str(e)[:200]}, 500)
            return

        if p == "/api/pc/pwa-config":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson(256000)
            if not isinstance(d, dict):
                self.jout({"ok": False, "error": "invalid_json"}, 400)
                return
            try:
                with LOCK:
                    incoming = d.get("config", d)
                    # If the EXE has already uploaded a binary background, keep its
                    # server-generated URL/hash even when another PC sends a config.
                    if isinstance(incoming, dict):
                        incoming = dict(incoming)
                        meta = load_background_meta()
                        if meta.get("sha256") and BACKGROUND_FILE.exists():
                            incoming["backgroundDataUrl"] = ""
                            incoming["backgroundHash"] = meta["sha256"]
                            incoming["backgroundUrl"] = "/pwa-background?v=" + str(meta["sha256"])[:16]
                    if isinstance(incoming, dict):
                        incoming["version"] = int(PUBLIC_CFG.get("version", 0) or 0) + 1
                        incoming["source"] = _client_id(d.get("client_id")) or "pc"
                        incoming["updated_at"] = now()
                    save_public_config(incoming)
                    saved = dict(PUBLIC_CFG)
            except Exception as e:
                self.jout({"ok": False, "error": "config_save_failed", "detail": str(e)[:200]}, 500)
                return
            self.jout({"ok": True, "config": saved, "version": int(saved.get("version", 0) or 0), "source": saved.get("source", ""), "updated_at": int(saved.get("updated_at", 0) or 0)})
            return

        if p == "/api/pwa/presets":
            if not self.pwa():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson()
            if not isinstance(d, dict):
                self.jout({"ok": False, "error": "invalid_json"}, 400)
                return
            try:
                with LOCK:
                    shared = update_shared_presets(d, "pwa")
            except Exception as e:
                self.jout({"ok": False, "error": "preset_save_failed", "detail": str(e)[:200]}, 500)
                return
            self.jout({"ok": True, "presets": shared})
            return

        if p == "/api/pc/access-code":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            self.jout({"ok": True, "code": PWA_CODE})
            return
        if p == "/api/pc/presets":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson()
            if not isinstance(d, dict):
                self.jout({"ok": False, "error": "invalid_json"}, 400)
                return
            try:
                with LOCK:
                    shared = update_shared_presets(d, _client_id(d.get("client_id")) or "pc")
            except Exception as e:
                self.jout({"ok": False, "error": "preset_save_failed", "detail": str(e)[:200]}, 500)
                return
            self.jout({"ok": True, "presets": shared})
            return

        if p == "/api/pwa/drafts":
            if not self.pwa():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson()
            if not isinstance(d, dict):
                self.jout({"ok": False, "error": "invalid_json"}, 400)
                return
            try:
                with LOCK:
                    shared = update_shared_drafts(d, "pwa")
            except Exception as e:
                self.jout({"ok": False, "error": "draft_save_failed", "detail": str(e)[:200]}, 500)
                return
            self.jout({"ok": True, "drafts": shared})
            return

        if p == "/api/pc/drafts":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson()
            if not isinstance(d, dict):
                self.jout({"ok": False, "error": "invalid_json"}, 400)
                return
            try:
                with LOCK:
                    shared = update_shared_drafts(d, _client_id(d.get("client_id")) or "pc")
            except Exception as e:
                self.jout({"ok": False, "error": "draft_save_failed", "detail": str(e)[:200]}, 500)
                return
            self.jout({"ok": True, "drafts": shared})
            return

        if p == "/api/pc/broadcast":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson()
            if not isinstance(d, dict):
                self.jout({"ok": False, "error": "invalid_json"}, 400)
                return
            origin = _client_id(d.get("origin_client_id"))
            event_id = clean(d.get("event_id"), 96)
            x, e = validate({"type": d.get("type"), "data": d.get("data") or {}})
            if e or x["type"] not in ("alert", "vehicle", "message", "notices_clear", "attention", "visibility", "harpa_played", "harpa_add", "welcome_present", "welcome_hide", "visitor_reset"):
                self.jout({"ok": False, "error": e or "type_invalid"}, 400)
                return
            with LOCK:
                targets = [cid for cid in sorted(modern_clients().keys()) if cid != origin]
                try:
                    c = enqueue_command(x["type"], x["data"], targets=targets, event_id=event_id)
                    if x["type"] == "harpa_add":
                        print("[RP1-HF3K] HARPA TX", event_id, x["data"].get("numbers", []), "targets=", targets)
                    if x["type"] == "visitor_reset":
                        print("[RP1-HF3K] VISITOR_RESET TX", event_id, "source=", x["data"].get("source", ""), "targets=", targets)
                except RuntimeError:
                    self.jout({"ok": False, "error": "queue_full"}, 503)
                    return
            self.jout({"ok": True, "queued": bool(c), "id": c["id"] if c else None, "targets": len(targets), "event_id": event_id})
            return

        if p == "/api/pc/ack":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson() or {}
            try:
                cid = int(d.get("id"))
            except Exception:
                self.jout({"ok": False, "error": "id_invalid"}, 400)
                return
            client_id = _client_id(d.get("client_id")) or "legacy"
            status = clean(d.get("status"), 30) or "processed"
            errtxt = clean(d.get("error"), 300)
            with LOCK:
                found = next((c for c in queue if c.get("id") == cid), None)
                if not found:
                    if cid in completions:
                        self.jout({"ok": True, "id": cid, "duplicate": True})
                        return
                    self.jout({"ok": False, "error": "not_found"}, 404)
                    return
                deliveries = found.setdefault("deliveries", {})
                if client_id not in deliveries:
                    self.jout({"ok": False, "error": "client_not_targeted"}, 409)
                    return
                ok = status in ("processed", "confirmed", "ok")
                delivery = deliveries[client_id]
                delivery["state"] = "acked" if ok else "failed"
                delivery["acked_at"] = now()
                delivery["status"] = status
                delivery["error"] = errtxt
                states = [str(v.get("state", "queued")) for v in deliveries.values()]
                terminal = all(st in ("acked", "failed") for st in states)
                if terminal:
                    all_ok = all(st == "acked" for st in states)
                    errors = [str(v.get("error", "")) for v in deliveries.values() if v.get("state") == "failed" and v.get("error")]
                    completions[cid] = {"ok": all_ok, "status": "processed" if all_ok else "failed", "error": " | ".join(errors)[:300], "at": now(), "targets": len(deliveries)}
                    if all_ok:
                        processed_total += 1
                    queue[:] = [c for c in queue if c.get("id") != cid]
                cutoff = now() - 120
                for k in list(completions.keys()):
                    if int(completions[k].get("at", 0)) < cutoff:
                        completions.pop(k, None)
                saveq()
            self.jout({"ok": True, "id": cid, "status": status, "client_id": client_id})
            return

        if p == "/api/command":
            if not self.pwa():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            d = self.rjson()
            if not isinstance(d, dict):
                self.jout({"ok": False, "error": "invalid_json"}, 400)
                return
            x, e = validate(d)
            if e:
                self.jout({"ok": False, "error": e}, 400)
                return
            with LOCK:
                online = active_clients()
                modern = {cid: info for cid, info in online.items() if info.get("modern")}
                legacy_present = any(not info.get("modern") for info in online.values())
                if modern:
                    targets = sorted(modern.keys())
                    # During a rolling update, one legacy delivery is kept so an
                    # R16 PC can continue to receive commands until it is upgraded.
                    if legacy_present:
                        targets.append("legacy")
                elif pc_online():
                    # Backward-compatible fallback while old R16 EXEs are the clients.
                    targets = ["legacy"]
                else:
                    self.jout({"ok": False, "error": "pc_offline"}, 503)
                    return
                if len(queue) >= MAX_QUEUE:
                    self.jout({"ok": False, "error": "queue_full"}, 503)
                    return
                deliveries = {tid: {"state": "queued", "delivered_at": None, "delivery_count": 0} for tid in targets}
                c = {"id": next_id, "event_id": "", "type": x["type"], "data": x["data"], "created": now(), "targets": targets, "deliveries": deliveries}
                next_id += 1
                queue.append(c)
                last_command = c["type"]
                saveq()
            # R18 waits for every PC that was online when the command was sent.
            deadline = time.time() + 20.0
            while time.time() < deadline:
                with LOCK:
                    result = completions.get(c["id"])
                if result:
                    if result.get("ok"):
                        self.jout({"ok": True, "confirmed": True, "id": c["id"], "status": result.get("status", "processed"), "targets": result.get("targets", len(targets))})
                    else:
                        self.jout({"ok": False, "confirmed": False, "id": c["id"], "error": "delivery_failed", "detail": result.get("error", ""), "targets": result.get("targets", len(targets))}, 502)
                    return
                time.sleep(0.12)
            self.jout({"ok": False, "confirmed": False, "queued": True, "id": c["id"], "error": "delivery_timeout", "targets": len(targets)}, 504)
            return

        self.jout({"error": "not_found"}, 404)

    def do_GET(self):
        parsed = urlparse(self.path)
        p = parsed.path
        # Dedicated receiver PWA. Ordinary reception PWAs have no control endpoint.
        if p == '/playback':
            self.textout(PLAYBACK_PAGE, 'text/html; charset=utf-8'); return
        if p == '/api/updates/version':
            state = auto_state()
            self.jout({k: state.get(k) for k in ('ok','installed_version','available_version','update_available','installer_ready','running')}); return
        if p == '/api/admin/update-status':
            if not self.pcauth(): self.jout({'ok':False,'error':'unauthorized'},401);return
            from urllib.parse import parse_qs
            refreshing = (parse_qs(parsed.query).get('refresh') or [''])[0] == '1'
            launched = False
            if refreshing and AUTO_UPDATER.is_file() and time.time()-AUTO_CHECK_AT[0]>12:
                with AUTO_LAUNCH_LOCK:
                    if time.time()-AUTO_CHECK_AT[0]>12 and not (AUTO_HOME / 'update.lock').is_dir():
                        AUTO_CHECK_AT[0]=time.time()
                        try:
                            with (AUTO_HOME / 'manual-check.log').open('ab') as log:
                                subprocess.Popen(['bash',str(AUTO_UPDATER),'--check'],cwd=str(AUTO_HOME),
                                                 stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                                                 start_new_session=True,close_fds=True)
                            launched=True
                        except OSError: pass
            state=auto_state();state['checking']=launched
            self.jout(state);return
        if p == '/api/playback/remote-status':
            if not remote_authorized(self.headers):
                self.jout({'ok': False, 'error': 'unauthorized'}, 401); return
            self.jout(play_snapshot()); return
        if p == '/api/playback/local-status':
            if not play_authorized(self.headers):self.jout({'ok':False,'error':'unauthorized'},401);return
            self.jout(play_snapshot());return
        if p == '/api/pc/playback':
            if not self.pcauth(): self.jout({'ok': False, 'error': 'unauthorized'}, 401); return
            self.jout(play_snapshot()); return
        if p == '/api/playback/next':
            from urllib.parse import parse_qs as playback_query
            opts=playback_query(parsed.query)
            try:
                wait=max(0,min(4,int(opts.get('wait',['0'])[0])))
                since=max(-1,int(opts.get('since',['-1'])[0]))
            except (ValueError,TypeError):
                self.jout({'ok':False,'error':'invalid_query'},400);return
            payload,code=play_next(self.headers,wait,since)
            self.jout(payload,code);return
        if p.startswith('/api/playback/file/'):
            if not play_authorized(self.headers):
                # Source URLs inside HTML5 video use a receiver token in the URL;
                # the token does not authorize other Stage endpoints.
                from urllib.parse import parse_qs
                tok = (parse_qs(parsed.query).get('token') or [''])[0]
                with PLAY_LOCK: allowed = play_receiver_token(tok) is not None
                if not allowed:
                    self.jout({'ok': False, 'error': 'unauthorized'}, 401); return
            sha = p.rsplit('/', 1)[-1]
            if not re.fullmatch('[a-f0-9]{64}', sha): self.jout({'ok': False, 'error': 'invalid_sha'}, 400); return
            with LOCK: info = TEAM_FILES['entries'].get(sha, {})
            if not info.get('stored_on_samsung') or int(info.get('expires_at') or 0) <= time.time() or not str(info.get('mime') or '').startswith(('video/', 'audio/')):
                self.jout({'ok': False, 'error': 'media_not_available'}, 404); return
            # Serve playable media, with Range support for seeking in HTML5 video/audio.
            path = team_file_blob(sha)
            if not path.is_file(): self.jout({'ok': False, 'error': 'blob_missing'}, 404); return
            mime = str(info.get('mime') or 'application/octet-stream')
            size = path.stat().st_size
            start, end = 0, size - 1
            ranged = False
            header = str(self.headers.get('Range') or '')
            if header:
                match = re.fullmatch(r'bytes=(\d*)-(\d*)', header.strip())
                if not match:
                    self.send_response(416); self.send_header('Content-Range', 'bytes */%d' % size); self.end_headers(); return
                a, b = match.groups()
                if a:
                    start = int(a); end = min(size - 1, int(b)) if b else size-1
                elif b:
                    start = max(0, size-int(b))
                if start >= size or end < start:
                    self.send_response(416); self.send_header('Content-Range', 'bytes */%d' % size); self.end_headers(); return
                ranged = True
            self.send_response(206 if ranged else 200)
            self.send_header('Content-Type', mime)
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(end-start+1))
            if ranged: self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, end, size))
            self.common(); self.end_headers()
            try:
                with path.open('rb') as fd:
                    fd.seek(start); remaining = end-start+1
                    while remaining > 0:
                        buf = fd.read(min(65536, remaining))
                        if not buf: break
                        self.wfile.write(buf); remaining -= len(buf)
            except (BrokenPipeError, ConnectionResetError, OSError): pass
            return
        if p == "/":
            self.textout(PAGE.replace('__STAGE_ROLE_ENROLLMENT__', 'on' if ROLE_CARDS_ENABLED else 'off'), "text/html; charset=utf-8")
            return
        if p in ("/manifest.webmanifest", "/manifest-r186-hf5.webmanifest", "/manifest-r186-hf5c.webmanifest"):
            self.textout(MANIFEST, "application/manifest+json; charset=utf-8")
            return
        if p in ("/icon-192.png", "/icon-hf5-192.png"):
            self.bytesout(ICON_192, "image/png", cache=True)
            return
        if p in ("/icon-512.png", "/icon-hf5-512.png"):
            self.bytesout(ICON_512, "image/png", cache=True)
            return
        if p == "/icon-hf5-maskable-192.png":
            self.bytesout(ICON_MASKABLE_192, "image/png", cache=True)
            return
        if p == "/icon-hf5-maskable-512.png":
            self.bytesout(ICON_MASKABLE_512, "image/png", cache=True)
            return
        if p == "/pwa-background":
            meta = load_background_meta()
            if not BACKGROUND_FILE.exists() or not meta.get("content_type"):
                self.bytesout(b"", "application/octet-stream", 404)
                return
            try:
                self.bytesout(BACKGROUND_FILE.read_bytes(), str(meta.get("content_type")), cache=True)
            except Exception:
                self.bytesout(b"", "application/octet-stream", 404)
            return
        if p in ("/sw.js", "/sw-hf5.js", "/sw-hf5c.js"):
            self.textout(SW, "application/javascript; charset=utf-8")
            return
        if p == "/health":
            with LOCK:
                pwa_count = len(active_pwa_clients())
                pc_count = len(active_clients())
            self.jout({"ok": True, "version": "0.6B", "public_pwa": True, "build": "mobile-r8-r18-6-rp1-hf18-playback-foreground-clipe", "persistent_session": True, "qr_auto_login": True, "multi_pc": True, "pwa_clients_active": pwa_count, "pc_clients_active": pc_count, "clients_total_active": pwa_count + pc_count, "pwa_client_ttl": PWA_CLIENT_TTL, "client_details_api": True, "replica_phase": REPLICA_PHASE, "replica_schema": REPLICA_SCHEMA, "replica_revision": int(replica_state.get("revision", 0) or 0), "replica_apply_enabled": False, "replica_control_api": True, "admin_restart_stage": True})
            return
        if p == "/api/pc/team-file-list":
            if not self.pcauth(): self.jout({"ok": False, "error": "unauthorized"}, 401); return
            with LOCK:
                entries = [dict(v) for v in TEAM_FILES["entries"].values()
                           if isinstance(v, dict) and v.get("stored_on_samsung")
                           and int(v.get("expires_at") or 0) > int(time.time())]
            self.jout({"ok": True, "files": entries[:200]})
            return
        if p.startswith("/api/pwa/team-files/") or p.startswith("/api/pc/team-files/"):
            isp = p.startswith("/api/pwa/")
            if not (self.pwa() if isp else self.pcauth()):
                self.jout({"ok": False, "error": "unauthorized"}, 401); return
            sha = team_file_hash(p.rsplit("/", 1)[-1])
            if not sha: self.jout({"ok": False, "error": "invalid_sha"}, 400); return
            team_file_send(self, sha)
            return
        if p in ("/api/pwa/team-chat", "/api/pc/team-chat"):
            is_pwa = p.startswith("/api/pwa/")
            if not (self.pwa() if is_pwa else self.pcauth()):
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                result = team_snapshot(team_owner_hash(self.headers.get("X-Stage-Device-Secret", "")) if is_pwa else "")
            self.jout(result)
            return

        if p == "/api/replica/status":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            from urllib.parse import parse_qs
            q = parse_qs(parsed.query)
            client_id = _client_id((q.get("client_id") or [""])[0])
            with LOCK:
                snap = replica_status_snapshot(client_id)
            self.jout(snap)
            return

        if p == "/api/pc/clients":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                snap = client_snapshot()
                snap.update({
                    "ok": True,
                    "pwa_client_ttl": PWA_CLIENT_TTL,
                    "pc_client_ttl": CLIENT_TTL,
                    "version": "0.6B-R18.6-RP1-HF3S",
                })
            self.jout(snap)
            return

        # HF3A: o EXE consulta a personalização global com GET; HF3 tinha
        # somente o POST acima, causando HTTP 404 a cada ciclo de sincronização.
        if p == "/api/pc/pwa-config":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                cfg = dict(PUBLIC_CFG)
            self.jout({"ok": True, "config": cfg, "version": int(cfg.get("version", 0) or 0), "source": cfg.get("source", ""), "updated_at": int(cfg.get("updated_at", 0) or 0)})
            return

        # HF2A: the Windows EXE queries this endpoint with GET.
        # HF2 accidentally exposed it only from do_POST, which returned 404 here.
        if p == "/api/pc/access-code":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            self.jout({"ok": True, "code": PWA_CODE})
            return
        if p == "/api/pwa/presets":
            if not self.pwa():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                shared = dict(SHARED_PRESETS)
            self.jout({"ok": True, "presets": shared})
            return
        if p == "/api/pc/presets":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                shared = dict(SHARED_PRESETS)
            self.jout({"ok": True, "presets": shared})
            return
        if p == "/api/pwa/drafts":
            if not self.pwa():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                shared = dict(SHARED_DRAFTS)
            self.jout({"ok": True, "drafts": shared})
            return
        if p == "/api/pc/drafts":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                shared = dict(SHARED_DRAFTS)
            self.jout({"ok": True, "drafts": shared})
            return
        if p == "/api/pwa/config":
            if not self.pwa():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                cfg = dict(PUBLIC_CFG)
                cfg["alertPresets"] = list(SHARED_PRESETS.get("alertPresets", []))
                cfg["messagePresets"] = list(SHARED_PRESETS.get("messagePresets", []))
                cfg["presetsVersion"] = int(SHARED_PRESETS.get("version", 0))
                fallbacks = active_local_fallbacks()
                cfg["localFallbackCandidates"] = fallbacks
                if fallbacks:
                    cfg["localFallbackHost"] = fallbacks[0]["host"]
                    cfg["localFallbackPort"] = fallbacks[0]["port"]
                else:
                    cfg["localFallbackHost"] = ""
                    cfg["localFallbackPort"] = 8090
                meta = load_background_meta()
                if meta.get("sha256") and BACKGROUND_FILE.exists():
                    cfg["backgroundDataUrl"] = ""
                    cfg["backgroundHash"] = meta["sha256"]
                    cfg["backgroundUrl"] = "/pwa-background?v=" + str(meta["sha256"])[:16]
            self.jout({"ok": True, "config": cfg})
            return
        if p == "/api/status":
            if not self.pwa():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            with LOCK:
                # /api/status is polled by every authenticated public PWA and
                # therefore doubles as a lightweight, exact session heartbeat.
                track_pwa_client(self.headers)
                online = active_clients()
                pwa_online = active_pwa_clients()
                names = sorted({clean(info.get("name"), 80) or "PC S-Present" for info in online.values()})
                count = len(online)
                payload = {
                    "server": "online",
                    "pc": "connected" if count > 0 or pc_online() else "disconnected",
                    "pc_count": count if count > 0 else (1 if pc_online() else 0),
                    "pc_names": names if names else ([pc_name] if pc_online() and pc_name else []),
                    "pc_name": names[0] if names else pc_name,
                    "pending": sum(1 for c in queue for d in c.get("deliveries", {}).values() if d.get("state") == "queued"),
                    "in_flight": sum(1 for c in queue for d in c.get("deliveries", {}).values() if d.get("state") == "delivered"),
                    "processed_total": processed_total,
                    "last_command": last_command,
                    "pwa_clients_active": len(pwa_online),
                    "pwa_client_ttl": PWA_CLIENT_TTL,
                    "version": "0.6B-R18.6-RP1-HF3S",
                }
            self.jout(payload)
            return
        if p == "/api/pc/next":
            if not self.pcauth():
                self.jout({"ok": False, "error": "unauthorized"}, 401)
                return
            from urllib.parse import parse_qs
            q = parse_qs(parsed.query)
            client_id = _client_id((q.get("client_id") or [""])[0]) or "legacy"
            with LOCK:
                t = now()
                c = None
                delivery = None
                for x in queue:
                    deliveries = x.get("deliveries", {})
                    d = deliveries.get(client_id)
                    if not isinstance(d, dict):
                        continue
                    state = d.get("state", "queued")
                    if state == "queued" or (state == "delivered" and t - int(d.get("delivered_at") or 0) >= REDELIVER):
                        c = x
                        delivery = d
                        break
                if c and delivery is not None:
                    delivery["state"] = "delivered"
                    delivery["delivered_at"] = t
                    delivery["delivery_count"] = int(delivery.get("delivery_count", 0)) + 1
                    saveq()
                    payload = {"ok": True, "command": {"id": c["id"], "event_id": c.get("event_id", ""), "type": c["type"], "data": c["data"], "created": c["created"], "delivery_count": delivery["delivery_count"], "client_id": client_id}}
                    if c.get("type") == "harpa_add":
                        print("[RP1-HF3K] HARPA RX", c.get("event_id", ""), c.get("data", {}).get("numbers", []), "client=", client_id)
                    if c.get("type") == "visitor_reset":
                        print("[RP1-HF3K] VISITOR_RESET RX", c.get("event_id", ""), "client=", client_id, "delivery=", delivery["delivery_count"])
                else:
                    payload = {"ok": True, "command": None}
            self.jout(payload)
            return
        self.jout({"error": "not_found"}, 404)

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))


def main():
    loadq()
    load_public_config()
    load_shared_drafts()
    load_shared_presets()
    load_replica_state()
    team_load()
    team_files_load()
    play_load()
    remote_load()
    role_load()
    threading.Thread(target=team_files_cleanup_loop, daemon=True).start()
    print("STAGE COMPANION SERVER 0.6B R18.6-RP1-HF3S")
    print("Config:", CFG_PATH.name)
    print("Local: http://192.168.2.5:%s" % PORT)
    print("Publico: https://adm.polegarmidiaserver.com.br")
    print("PWA mobile R18.6-RP1-HF3R + reordenação Harpa/Louvor + fallback LAN multi-PC + visitor_reset.")
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()

if __name__ == "__main__":
    main()
