import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import psutil
import subprocess
import threading
import queue
import time
import re
import csv
from collections import deque

BG, CARD, BLUE, GREEN = '#0b1120', '#172033', '#38bdf8', '#4ade80'
root = tk.Tk()
root.title('NetWatch | Linux Network Monitor')
root.geometry('850x790')
root.minsize(700, 680)
root.configure(bg=BG)
interfaces = [n for n in psutil.net_io_counters(pernic=True) if n != 'lo'] or ['lo']
interface = tk.StringVar(value='eth0' if 'eth0' in interfaces else interfaces[0])
status = tk.StringVar(value='Checking...')
running = True
previous = None
last_time = time.monotonic()
received = sent = 0
history = deque(maxlen=60)
records = []
results = queue.Queue()
ping_busy = False
auto_test = tk.BooleanVar(value=True)
test_busy = threading.Event()
test_results = queue.Queue()

header = tk.Frame(root, bg=BG)
header.pack(fill='x', padx=24, pady=15)
tk.Label(header, text='NETWATCH', font=('Arial', 26, 'bold'), bg=BG, fg=BLUE).pack(side='left')
tk.Label(header, textvariable=status, bg=BG, fg=GREEN, font=('Arial', 12)).pack(side='right')
tk.Label(root, text='Linux Internet Usage Monitoring System | OS Lab Project', bg=BG, fg='#94a3b8').pack()
bar = tk.Frame(root, bg=BG)
bar.pack(fill='x', padx=24, pady=12)
tk.Label(bar, text='Network interface:', bg=BG, fg='white').pack(side='left')
selector = ttk.Combobox(bar, textvariable=interface, values=interfaces, state='readonly', width=16)
selector.pack(side='left', padx=10)
tk.Label(bar, text='Ping target: 1.1.1.1', bg=BG, fg='#94a3b8').pack(side='right')

values = {}
def cards(parent, items):
    for i, (key, title, color, initial) in enumerate(items):
        parent.columnconfigure(i, weight=1)
        frame = tk.Frame(parent, bg=CARD, padx=12, pady=12)
        frame.grid(row=0, column=i, sticky='nsew', padx=4)
        tk.Label(frame, text=title, bg=CARD, fg='#cbd5e1').pack(anchor='w')
        values[key] = tk.StringVar(value=initial)
        tk.Label(frame, textvariable=values[key], bg=CARD, fg=color, font=('Arial', 19, 'bold')).pack(anchor='w')

row = tk.Frame(root, bg=BG); row.pack(fill='x', padx=20)
cards(row, [('down','Download speed',BLUE,'0.00 Mbps'),('up','Upload speed',GREEN,'0.00 Mbps'),('ping','Latency','#fbbf24','-- ms'),('loss','Packet loss',GREEN,'-- %')])
panel = tk.Frame(root, bg=CARD); panel.pack(fill='both', expand=True, padx=24, pady=12)
tk.Label(panel, text='Live Network Traffic (last 60 samples)', bg=CARD, fg='white', font=('Arial',14,'bold')).pack(anchor='w', padx=14, pady=8)
tk.Label(panel, text='Blue: Download     Green: Upload     |     Mbps', bg=CARD, fg='#cbd5e1').pack(anchor='w', padx=14)
canvas = tk.Canvas(panel, bg=CARD, highlightthickness=0, height=220)
canvas.pack(fill='both', expand=True, padx=10, pady=8)
row = tk.Frame(root, bg=BG); row.pack(fill='x', padx=20)
cards(row, [('received','Session downloaded',BLUE,'0.00 MB'),('sent','Session uploaded',GREEN,'0.00 MB')])

def draw_graph():
    canvas.delete('all')
    w, h = max(canvas.winfo_width(), 100), max(canvas.winfo_height(), 100)
    left, right, top, bottom = 65, w-15, 12, h-25
    scale = max([0.01] + [max(pair) for pair in history])
    for i in range(5):
        y = bottom - (bottom-top)*i/4
        canvas.create_line(left,y,right,y,fill='#334155',dash=(3,4))
        canvas.create_text(left-7,y,text=f'{scale*i/4:.2f}',anchor='e',fill='#94a3b8')
    canvas.create_text(left,bottom+12,text='Older',anchor='w',fill='#94a3b8')
    canvas.create_text(right,bottom+12,text='Now',anchor='e',fill='#94a3b8')
    for index,color in [(0,BLUE),(1,GREEN)]:
        points=[]
        for i,pair in enumerate(history):
            x=right-(len(history)-1-i)*(right-left)/59
            y=bottom-pair[index]/scale*(bottom-top)
            points.extend([x,y])
        if len(points)>=4: canvas.create_line(*points,fill=color,width=2)
        elif points: canvas.create_oval(points[0]-2,points[1]-2,points[0]+2,points[1]+2,fill=color,outline=color)

def sample():
    global previous,last_time,received,sent
    current=psutil.net_io_counters(pernic=True).get(interface.get())
    now=time.monotonic()
    if running and current and previous:
        elapsed=max(now-last_time,0.001)
        rx=max(0,current.bytes_recv-previous.bytes_recv)
        tx=max(0,current.bytes_sent-previous.bytes_sent)
        received+=rx; sent+=tx
        down=rx*8/elapsed/1_000_000; up=tx*8/elapsed/1_000_000
        history.append((down,up))
        values['down'].set(f'{down:.2f} Mbps'); values['up'].set(f'{up:.2f} Mbps')
        values['received'].set(f'{received/1_000_000:.2f} MB'); values['sent'].set(f'{sent/1_000_000:.2f} MB')
        records.append([time.strftime('%Y-%m-%d %H:%M:%S'),interface.get(),round(down,3),round(up,3),received,sent])
        draw_graph()
    previous=current; last_time=now
    root.after(1000,sample)

def ping_worker(name):
    try:
        p=subprocess.run(['ping','-I',name,'-c','4','-W','2','1.1.1.1'],capture_output=True,text=True,timeout=15,env={'LC_ALL':'C','PATH':'/usr/bin:/bin'})
        times=re.findall(r'time=([\d.]+)',p.stdout)
        loss=re.search(r'([\d.]+)% packet loss',p.stdout)
        results.put((name,'Connected' if times else 'No ping reply',f'{sum(map(float,times))/len(times):.1f} ms' if times else 'N/A',loss.group(1)+'%' if loss else 'N/A'))
    except (OSError,subprocess.TimeoutExpired):
        results.put((name,'Check failed','N/A','N/A'))

def ping_loop():
    global ping_busy
    if running and not ping_busy:
        ping_busy=True
        threading.Thread(target=ping_worker,args=(interface.get(),),daemon=True).start()
    root.after(5000,ping_loop)

def read_results():
    global ping_busy
    while not results.empty():
        name,state,ping,loss=results.get()
        ping_busy=False
        if running and name==interface.get():
            status.set(state); values['ping'].set(ping); values['loss'].set(loss)
    root.after(200,read_results)

# Download a small real test payload periodically, without blocking the GUI.
def traffic_worker():
    try:
        result = subprocess.run([
            'curl', '-fLsS', '--connect-timeout', '5', '--max-time', '15',
            '--limit-rate', '150k', '-o', '/dev/null',
            'https://speed.cloudflare.com/__down?bytes=1500000'
        ], capture_output=True, text=True, timeout=18)
        if result.returncode == 0:
            test_results.put('Automatic test: successful')
        else:
            test_results.put('Test failed: ' + result.stderr.strip()[:100])
    except (OSError, subprocess.TimeoutExpired) as error:
        test_results.put('Test failed: ' + str(error)[:100])
    finally:
        test_busy.clear()


def traffic_loop():
    while not test_results.empty():
        test_status.set(test_results.get())
    if running and auto_test.get() and not test_busy.is_set():
        test_busy.set()
        test_status.set('Automatic test: downloading...')
        threading.Thread(target=traffic_worker, daemon=True).start()
    elif not running or not auto_test.get():
        test_status.set('Automatic test: off / paused')
    root.after(1000, traffic_loop)


def start():
    global running,previous,last_time
    if not running:
        previous=psutil.net_io_counters(pernic=True).get(interface.get()); last_time=time.monotonic()
        running=True; status.set('Checking...')

def pause():
    global running
    running=False; status.set('Paused')

def reset(event=None):
    global previous,last_time,received,sent
    received=sent=0; history.clear(); records.clear()
    previous=psutil.net_io_counters(pernic=True).get(interface.get()); last_time=time.monotonic()
    for key in ['down','up']: values[key].set('0.00 Mbps')
    for key in ['received','sent']: values[key].set('0.00 MB')
    values['ping'].set('-- ms'); values['loss'].set('-- %'); status.set('Checking...' if running else 'Paused')
    draw_graph()

def export():
    path=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV report','*.csv')],initialfile='netwatch_report.csv')
    if path:
        try:
            with open(path,'w',newline='') as f:
                writer=csv.writer(f); writer.writerow(['Time','Interface','Download Mbps','Upload Mbps','Session received bytes','Session sent bytes']); writer.writerows(records)
            messagebox.showinfo('NetWatch','Report saved successfully.')
        except OSError as e: messagebox.showerror('Export failed',str(e))

buttons=tk.Frame(root,bg=BG); buttons.pack(pady=12)
for title,action in [('Start',start),('Pause',pause),('Reset',reset),('Export CSV',export)]:
    tk.Button(buttons,text=title,command=action,bg='#263449',fg='white',activebackground='#334155',activeforeground='white',relief='flat',padx=18,pady=7).pack(side='left',padx=5)
test_status = tk.StringVar(value='Automatic test: starting')
tk.Checkbutton(root, text='Automatic traffic test (continuous, limited to 150 KiB/s)', variable=auto_test, bg=BG, fg='white', selectcolor=CARD, activebackground=BG, activeforeground='white').pack()
tk.Label(root, textvariable=test_status, bg=BG, fg='#94a3b8').pack()
tk.Label(root,text='Session statistics only | WSL monitors Linux network traffic',bg=BG,fg='#94a3b8').pack(pady=(0,10))
selector.bind('<<ComboboxSelected>>',reset)
canvas.bind('<Configure>',lambda event:draw_graph())
sample(); ping_loop(); read_results(); traffic_loop()
root.mainloop()
