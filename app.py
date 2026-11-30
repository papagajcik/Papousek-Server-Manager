import json, os, re, shlex, subprocess, sys
from pathlib import Path
from PySide6.QtCore import QThread, Signal, QTimer, Qt
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QListWidget,QPushButton,QLabel,QLineEdit,QSpinBox,QFormLayout,QDialog,QDialogButtonBox,QPlainTextEdit,QTabWidget,QProgressBar,QMessageBox,QInputDialog,QFileDialog,QComboBox,QTableWidget,QTableWidgetItem,QHeaderView)

from backend import transfer, action, remote_path

BASE=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'papousek-server-manager'
BASE.mkdir(parents=True,exist_ok=True,mode=0o700)
DB=BASE/'servers.json'
MONITOR=r'''LC_ALL=C; export LC_ALL
printf 'HOST '; hostname
printf 'UP '; cat /proc/uptime
printf 'CPU1 '; head -n1 /proc/stat
sleep 1
printf 'CPU2 '; head -n1 /proc/stat
awk '/^MemTotal:/{t=$2}/^MemAvailable:/{a=$2}END{if(t)printf "RAM %.0f\n",100*(t-a)/t}' /proc/meminfo
printf 'DISK '; df -P / | tail -n1 | awk '{print $5}'
printf 'LOAD '; cat /proc/loadavg
'''

def ssh_args(s):
    return ['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8','-p',str(s['port']),'-l',s['user'],'--',s['host']]

def parse_metrics(raw):
    d={line.split(' ',1)[0]:line.split(' ',1)[1] for line in raw.splitlines() if ' ' in line}
    a,b=([int(x) for x in d[k].split()[1:9]] for k in ('CPU1','CPU2'))
    delta=[y-x for x,y in zip(a,b)]; total=sum(delta)
    cpu=round(100*(total-delta[3]-delta[4])/total) if total>0 else 0
    return d,cpu,int(d['RAM']),int(d['DISK'].strip('%'))

class Job(QThread):
    result=Signal(object,object,str)
    def __init__(self,s,kind,cmd):
        super().__init__(); self.s=s.copy(); self.kind=kind; self.cmd=cmd
    def run(self):
        try:
            p=transfer(self.s,*self.cmd) if self.kind=='transfer' else subprocess.run(ssh_args(self.s)+[self.cmd],capture_output=True,text=True,errors='replace',timeout=25)
            self.result.emit(self.s,self.kind,p.stdout if p.returncode==0 else 'CHYBA: '+(p.stderr or p.stdout))
        except Exception as e: self.result.emit(self.s,self.kind,'CHYBA: '+str(e))

class ServerDialog(QDialog):
    def __init__(self,parent,s=None):
        super().__init__(parent); self.setWindowTitle('SSH připojení'); s=s or {}; f=QFormLayout(self)
        self.name=QLineEdit(s.get('name','')); self.host=QLineEdit(s.get('host','')); self.user=QLineEdit(s.get('user','')); self.port=QSpinBox(); self.port.setRange(1,65535); self.port.setValue(s.get('port',22))
        for label,w in [('Název',self.name),('Host / IP',self.host),('SSH uživatel',self.user),('Port',self.port)]: f.addRow(label,w)
        f.addRow(QLabel('Používá SSH klíče a ssh-agent. Hesla se neukládají.'))
        b=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel); b.accepted.connect(self.validate); b.rejected.connect(self.reject); f.addRow(b)
    def validate(self):
        if not self.name.text().strip() or not re.fullmatch(r'[A-Za-z0-9_:][A-Za-z0-9_.:%-]*',self.host.text().strip()) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',self.user.text().strip()):
            QMessageBox.warning(self,'Neplatný vstup','Vyplň název, platný host a SSH uživatele.'); return
        self.accept()
    def data(self): return dict(name=self.name.text().strip(),host=self.host.text().strip(),user=self.user.text().strip(),port=self.port.value())

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('Papousek Server Manager · 1.0'); self.resize(1050,680); self.jobs=[]; self.history={}; self.loaded_path=None
        try: self.servers=json.loads(DB.read_text()) if DB.exists() else []
        except Exception: self.servers=[]; QMessageBox.warning(self,'Konfigurace','Soubor serverů nelze načíst.')
        root=QWidget(); self.setCentralWidget(root); layout=QHBoxLayout(root); side=QVBoxLayout(); layout.addLayout(side,1); side.addWidget(QLabel('PAPOUSEK / SERVERS')); self.list=QListWidget(); side.addWidget(self.list)
        for t,fn in [('＋ Přidat server',self.add),('Upravit',self.edit),('Odebrat',self.remove)]: self.button(side,t,fn)
        main=QVBoxLayout(); layout.addLayout(main,3); self.heading=QLabel('Vyber server'); self.heading.setObjectName('heading'); main.addWidget(self.heading); self.status=QLabel('Připraveno'); self.status.setWordWrap(True); main.addWidget(self.status)
        self.tabs=QTabWidget(); main.addWidget(self.tabs)
        dash=QWidget(); dl=QVBoxLayout(dash); self.bars=[]
        for name in ['CPU','RAM','Disk /']:
            dl.addWidget(QLabel(name)); bar=QProgressBar(); bar.setRange(0,100); bar.setFormat('—'); dl.addWidget(bar); self.bars.append(bar)
        self.graph=QLabel(''); self.graph.setStyleSheet('font-family:monospace;font-size:19px;color:#b99aff'); dl.addWidget(self.graph); self.info=QLabel(''); self.info.setWordWrap(True); dl.addWidget(self.info); self.button(dl,'Obnovit monitoring',self.refresh); dl.addStretch(); self.tabs.addTab(dash,'Přehled')
        term=QWidget(); tl=QVBoxLayout(term); self.button(tl,'Otevřít interaktivní SSH v Konsole',lambda:self.external(False)); self.command=QLineEdit(); self.command.setPlaceholderText('Příkaz, např. uptime'); tl.addWidget(self.command); self.button(tl,'Spustit příkaz',self.run_command); self.command.returnPressed.connect(self.run_command); self.output=self.output_box(tl); self.tabs.addTab(term,'SSH')
        files=QWidget(); fl=QVBoxLayout(files); self.path=QLineEdit('/'); fl.addWidget(self.path); self.button(fl,'Zobrazit adresář',self.browse); self.button(fl,'Otevřít SFTP v Konsole',lambda:self.external(True)); self.filelist=QListWidget(); fl.addWidget(self.filelist); self.filelist.itemDoubleClicked.connect(self.open_folder); self.button(fl,'↑ Nadřazený adresář',self.parent_folder); self.button(fl,'Stáhnout vybraný soubor',self.download); self.button(fl,'Nahrát soubor',self.upload); self.fileout=self.output_box(fl); self.tabs.addTab(files,'Soubory')
        docker=QWidget(); do=QVBoxLayout(docker); self.button(do,'Seznam kontejnerů',lambda:self.start('docker','docker ps -a')); self.controls(do,'docker',['start','stop','restart','logs','inspect']); self.dockerout=self.output_box(do); self.tabs.addTab(docker,'Docker')
        services=QWidget(); sl=QVBoxLayout(services); self.button(sl,'Seznam služeb',lambda:self.start('services','systemctl list-units --type=service --all --no-pager')); self.controls(sl,'services',['status','start','stop','restart']); self.svcout=self.output_box(sl); self.tabs.addTab(services,'Služby')
        ops=QWidget(); ol=QVBoxLayout(ops); self.button(ol,'Procesy',lambda:self.start('ops','ps aux | head -n 100')); self.button(ol,'Disky',lambda:self.start('ops','df -h')); self.button(ol,'Síť',lambda:self.start('ops','ip -brief addr; cat /proc/net/dev')); self.button(ol,'Systémové logy',lambda:self.start('ops','journalctl -n 100 --no-pager')); self.button(ol,'Informace o systému',lambda:self.start('ops','uname -a; cat /etc/os-release')); self.opsout=self.output_box(ol); self.tabs.addTab(ops,'Systém'); self.list.currentRowChanged.connect(self.selected); self.reload(); self.timer=QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(15000)
    def button(self,layout,text,fn):
        b=QPushButton(text); b.clicked.connect(fn); layout.addWidget(b)
    def output_box(self,layout):
        w=QPlainTextEdit(); w.setReadOnly(True); layout.addWidget(w); return w
    def save(self):
        tmp=DB.with_suffix('.tmp'); tmp.write_text(json.dumps(self.servers,ensure_ascii=False,indent=2)); tmp.chmod(0o600); tmp.replace(DB)
    def reload(self,row=0):
        self.list.clear(); self.list.addItems([s['name'] for s in self.servers]); self.list.setCurrentRow(min(row,len(self.servers)-1))
    def current(self):
        i=self.list.currentRow(); return self.servers[i] if 0<=i<len(self.servers) else None
    def add(self):
        d=ServerDialog(self)
        if d.exec(): self.servers.append(d.data()); self.save(); self.reload(len(self.servers)-1)
    def edit(self):
        s=self.current()
        if s:
            d=ServerDialog(self,s)
            if d.exec():
                i=self.list.currentRow(); self.servers[i]=d.data(); self.save(); self.reload(i)
    def remove(self):
        if self.current() and QMessageBox.question(self,'Odebrat','Odebrat uložené připojení?')==QMessageBox.Yes:
            self.servers.pop(self.list.currentRow()); self.save(); self.reload()
    def selected(self,*_):
        s=self.current(); self.heading.setText(s['name'] if s else 'Vyber server'); self.status.setText('Připojování…' if s else 'Bez serveru'); self.info.clear(); self.graph.clear(); self.filelist.clear(); self.loaded_path=None; self.path.setText('/')
        for b in self.bars: b.setValue(0); b.setFormat('—')
        for w in [self.output,self.fileout,self.dockerout,self.svcout,self.opsout]: w.clear()
        if s:self.refresh()
    def start(self,kind,cmd):
        s=self.current()
        if not s:return
        if any(j.isRunning() and j.s==s and j.kind==kind for j in self.jobs):return
        j=Job(s,kind,cmd); self.jobs.append(j); j.result.connect(self.receive); j.finished.connect(lambda:self.cleanup(j)); j.start()
    def cleanup(self,j):
        if j in self.jobs:self.jobs.remove(j)
        j.deleteLater()
    def refresh(self): self.start('monitor',MONITOR)
    def run_command(self):
        if self.command.text().strip():self.start('command',self.command.text())
    def controls(self,layout,kind,verbs):
        target=QLineEdit(); target.setPlaceholderText('Název kontejneru' if kind=='docker' else 'např. nginx.service'); layout.addWidget(target)
        row=QHBoxLayout(); layout.addLayout(row)
        for verb in verbs:self.button(row,verb,lambda checked=False,v=verb:self.manage(kind,v,target.text().strip()))
    def manage(self,kind,verb,target):
        try: cmd=action(kind,verb,target)
        except ValueError as e: QMessageBox.warning(self,'Akce',str(e)); return
        if verb in ('start','stop','restart') and QMessageBox.question(self,'Potvrzení',f'{verb}: {target} na {self.current()["name"] if self.current() else "—"}?')!=QMessageBox.Yes:return
        self.start(kind,cmd)
    def browse(self):
        path=self.path.text() or '/'
        if any(j.isRunning() and j.s==self.current() and j.kind=='files' for j in self.jobs):return
        self.loaded_path=path; self.filelist.clear(); self.start('files','cd -- '+shlex.quote(path)+' && for f in ./* ./.[!.]* ./..?*; do [ -e "$f" ] || [ -L "$f" ] || continue; if [ -d "$f" ]; then printf "D\\t%s\\n" "${f#./}"; else printf "F\\t%s\\n" "${f#./}"; fi; done')
    def selected_file(self):
        item=self.filelist.currentItem()
        if self.loaded_path!=self.path.text():return None
        if not item:return None
        return item.data(Qt.UserRole)
    def parent_folder(self):
        from pathlib import PurePosixPath
        self.path.setText(str(PurePosixPath(self.path.text() or '/').parent)); self.browse()
    def open_folder(self,item):
        kind,name=item.data(Qt.UserRole)
        if self.loaded_path!=self.path.text():return
        if kind=='D':
            self.path.setText(remote_path(self.path.text(),name)); self.browse()
    def download(self):
        item=self.selected_file()
        if not item or item[0]!='F' or not self.current():return
        local,_=QFileDialog.getSaveFileName(self,'Uložit soubor',item[1])
        if local:self.start('transfer',('get',remote_path(self.path.text(),item[1]),local))
    def upload(self):
        if not self.current():return
        local,_=QFileDialog.getOpenFileName(self,'Nahrát soubor')
        if not local:return
        remote=remote_path(self.path.text(),Path(local).name)
        if QMessageBox.question(self,'Nahrát',f'Nahrát do {remote}? Existující soubor může být přepsán.')==QMessageBox.Yes:self.start('transfer',('put',remote,local))
    def external(self,sftp):
        s=self.current()
        if not s:return
        args=['sftp','-P',str(s['port']),'-o','StrictHostKeyChecking=ask','--',s['user']+'@'+('['+s['host']+']' if ':' in s['host'] else s['host'])] if sftp else ['ssh','-p',str(s['port']),'-l',s['user'],'-o','StrictHostKeyChecking=ask','--',s['host']]
        try: subprocess.Popen(['konsole','--hold','-e']+args)
        except OSError as e:QMessageBox.warning(self,'Terminál',str(e))
    def receive(self,s,kind,out):
        if s!=self.current():return
        if kind=='files':
            self.fileout.setPlainText(out if out.startswith('CHYBA:') else 'Adresář načten.'); self.filelist.clear()
            from PySide6.QtWidgets import QListWidgetItem
            for line in out.splitlines():
                k,sep,n=line.partition('\t')
                if sep and k in ('D','F') and n and '/' not in n and n not in ('.','..'):
                    item=QListWidgetItem(('📁 ' if k=='D' else '📄 ')+n); item.setData(Qt.UserRole,(k,n)); self.filelist.addItem(item)
            return
        if kind=='transfer':
            self.fileout.setPlainText(out or 'Přenos dokončen.'); return
        if kind!='monitor':
            {'command':self.output,'docker':self.dockerout,'services':self.svcout,'ops':self.opsout}[kind].setPlainText(out or 'Dokončeno.'); return
        if out.startswith('CHYBA:'):
            self.status.setText('Monitoring nedostupný: '+out); self.info.clear()
            for b in self.bars:b.setFormat('—'); b.setValue(0)
            return
        try:
            d,cpu,ram,disk=parse_metrics(out)
            h=self.history.setdefault((s['host'],s['port'],s['user']),[]); h.append(cpu); del h[:-40]; self.graph.setText('CPU  '+''.join('▁▂▃▄▅▆▇█'[min(7,max(0,int(v*8/101)))] for v in h))
            for b,v in zip(self.bars,[cpu,ram,disk]):b.setValue(max(0,min(100,v))); b.setFormat('%p%')
            self.status.setText('● Online — SSH ověřeno'); self.info.setText('Hostname: '+d['HOST']+'\nUptime: '+str(round(float(d['UP'].split()[0])/3600,1))+' h\nLoad: '+d['LOAD'])
        except Exception as e:self.status.setText('Nelze načíst metriky: '+str(e))
    def closeEvent(self,event):
        self.timer.stop()
        if any(j.isRunning() for j in self.jobs):
            event.ignore(); self.timer.start(15000); QMessageBox.information(self,'Probíhá SSH','Počkej na dokončení aktivního SSH požadavku (monitoring max. 25 s, přenos max. 300 s) a zavři aplikaci znovu.'); return
        event.accept()

STYLE='''QWidget{background:#15151d;color:#eee;font-size:14px} QLineEdit,QPlainTextEdit,QListWidget,QSpinBox{background:#20202b;border:1px solid #393949;border-radius:6px;padding:7px} QPushButton{background:#302447;border:1px solid #6549a0;border-radius:7px;padding:9px} QPushButton:hover{background:#49346c} QListWidget::item{padding:10px} QListWidget::item:selected{background:#6546a5} QProgressBar{border:1px solid #393949;border-radius:6px;text-align:center;min-height:25px} QProgressBar::chunk{background:#9966ff;border-radius:5px} QTabBar::tab{padding:10px;background:#232330} QTabBar::tab:selected{background:#49346c} QLabel#heading{font-size:26px;font-weight:bold}'''
if __name__=='__main__':
    app=QApplication(sys.argv); app.setStyle('Fusion'); app.setStyleSheet(STYLE); w=Window(); w.show(); sys.exit(app.exec())
