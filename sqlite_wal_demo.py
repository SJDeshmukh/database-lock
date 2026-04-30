import tkinter as tk
from tkinter import ttk
import sqlite3
import threading
import time
import queue
import random
import os
import math

# --- Configuration ---
DB_NAME = "wal_demo.db"
WRITER_COLOR = "#e74c3c"  # Redish
READER_COLOR = "#3498db"  # Blueish
DB_COLOR = "#2c3e50"      # Dark Blue/Grey (Main DB)
WAL_COLOR = "#f1c40f"     # Yellow (WAL)
BG_COLOR = "#ecf0f1"      # Light Grey Background
TEXT_COLOR = "#2c3e50"    # Dark Text

WAL_CAPACITY = 3  # Number of visual slots in WAL before "Checkpoint"

class DatabaseManager:
    def __init__(self, db_name):
        self.db_name = db_name
        self.init_db()

    def init_db(self):
        if os.path.exists(self.db_name):
            try:
                os.remove(self.db_name)
            except OSError:
                pass
        
        conn = sqlite3.connect(self.db_name)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("CREATE TABLE IF NOT EXISTS data (id INTEGER PRIMARY KEY, value TEXT)")
        conn.commit()
        conn.close()

    def get_connection(self):
        return sqlite3.connect(self.db_name)

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("SQLite WAL Concurrency Demo - Educational Mode")
        self.root.geometry("1000x700")
        self.root.configure(bg=BG_COLOR)

        self.db_manager = DatabaseManager(DB_NAME)
        self.msg_queue = queue.Queue()
        self.running = False
        
        # Statistics
        self.total_writes = 0
        self.total_reads = 0
        
        # Visual State
        self.wal_blocks = [] # List of rect IDs in the visual WAL
        self.animations = [] 
        self.cw = 1000
        self.ch = 400

        self.setup_ui()
        self.process_queue()

    def setup_ui(self):
        # Styles
        style = ttk.Style()
        style.theme_use('clam')
        style.configure("TFrame", background=BG_COLOR)
        style.configure("TLabel", background=BG_COLOR, foreground=TEXT_COLOR, font=("Helvetica", 12))
        style.configure("TButton", font=("Helvetica", 12, "bold"))
        
        # Main Layout
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Header
        header_label = ttk.Label(main_frame, text="How SQLite WAL Works", 
                                 font=("Helvetica", 24, "bold"), foreground="#2c3e50")
        header_label.pack(pady=(10, 5))
        
        sub_label = ttk.Label(main_frame, text="1. Writers append to the WAL (Yellow).  2. Readers check WAL + Main DB.  3. WAL is periodically copied to Main DB (Checkpoint).",
                              font=("Helvetica", 11), foreground="#7f8c8d")
        sub_label.pack(pady=5)

        # Canvas Area
        self.canvas = tk.Canvas(main_frame, bg="white", height=400, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, pady=10)
        self.root.bind("<Configure>", self.on_resize)

        # Stats & Controls
        control_frame = ttk.Frame(main_frame)
        control_frame.pack(fill=tk.X, pady=10)

        # Stats
        self.write_stat_var = tk.StringVar(value="Writes: 0")
        self.read_stat_var = tk.StringVar(value="Reads: 0")
        
        ttk.Label(control_frame, textvariable=self.write_stat_var, foreground=WRITER_COLOR, font=("bold")).pack(side=tk.LEFT, padx=20)
        ttk.Label(control_frame, textvariable=self.read_stat_var, foreground=READER_COLOR, font=("bold")).pack(side=tk.RIGHT, padx=20)

        # Buttons
        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(pady=10)
        
        self.start_btn = ttk.Button(btn_frame, text="Start Simulation", command=self.start_simulation)
        self.start_btn.pack(side=tk.LEFT, padx=10)
        
        self.stop_btn = ttk.Button(btn_frame, text="Stop", command=self.stop_simulation, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=10)

    def on_resize(self, event):
        if event.widget == self.canvas:
            self.cw = event.width
            self.ch = event.height
            self.draw_static_elements()
            # Redraw existing WAL blocks if any
            self.redraw_wal_blocks()

    def draw_static_elements(self):
        self.canvas.delete("static")
        cx, cy = self.cw / 2, self.ch / 2
        
        # --- Main DB File (Bottom) ---
        db_w, db_h = 160, 120
        self.db_x = cx
        self.db_y = cy + 80
        self.canvas.create_rectangle(cx - db_w/2, self.db_y - db_h/2, cx + db_w/2, self.db_y + db_h/2, 
                                     fill=DB_COLOR, outline="black", width=2, tags="static")
        self.canvas.create_text(cx, self.db_y, text="Main DB File\n(Permanent)", fill="white", font=("Helvetica", 14, "bold"), tags="static")

        # --- WAL File (Top) ---
        wal_w, wal_h = 140, 160
        self.wal_x = cx
        self.wal_y = cy - 80
        self.wal_rect = (cx - wal_w/2, self.wal_y - wal_h/2, cx + wal_w/2, self.wal_y + wal_h/2)
        
        # Draw "Notebook" lines for WAL
        self.canvas.create_rectangle(self.wal_rect, fill="#fdfefe", outline=WAL_COLOR, width=3, dash=(5, 2), tags="static")
        self.canvas.create_text(cx, self.wal_y - wal_h/2 - 15, text="WAL File (Journal)", fill=WAL_COLOR, font=("Helvetica", 12, "bold"), tags="static")
        
        # --- Writer Station (Left) ---
        self.canvas.create_oval(40, cy-40, 120, cy+40, fill=WRITER_COLOR, outline="white", width=2, tags="static")
        self.canvas.create_text(80, cy, text="Writer", fill="white", font=("bold"), tags="static")
        
        # --- Reader Station (Right) ---
        self.canvas.create_oval(self.cw-120, cy-40, self.cw-40, cy+40, fill=READER_COLOR, outline="white", width=2, tags="static")
        self.canvas.create_text(self.cw-80, cy, text="Reader", fill="white", font=("bold"), tags="static")

        # Arrows/Flow
        # Arrow from Writer to WAL
        self.draw_arrow(130, cy, cx - wal_w/2 - 10, self.wal_y, color=WRITER_COLOR)
        # Arrow from Reader to DB complex
        self.draw_arrow(self.cw - 130, cy, cx + db_w/2 + 10, self.db_y, color=READER_COLOR)

    def draw_arrow(self, x1, y1, x2, y2, color):
        self.canvas.create_line(x1, y1, x2, y2, arrow=tk.LAST, width=3, fill=color, tags="static")

    def redraw_wal_blocks(self):
        # Clear old blocks
        self.canvas.delete("wal_block")
        # Re-create blocks based on current count
        count = len(self.wal_blocks)
        self.wal_blocks = [] # Reset and rebuild
        for i in range(count):
            self.add_visual_wal_block()

    def add_visual_wal_block(self):
        # Calculate position inside WAL rect
        # Stack from top
        wal_w, wal_h = 140, 160
        slot_h = wal_h / WAL_CAPACITY
        
        idx = len(self.wal_blocks)
        if idx >= WAL_CAPACITY: return # Visual full
        
        bx = self.wal_x
        by = (self.wal_y - wal_h/2) + (idx * slot_h) + (slot_h/2)
        
        # Draw block
        w = wal_w - 20
        h = slot_h - 4
        
        rect_id = self.canvas.create_rectangle(bx - w/2, by - h/2, bx + w/2, by + h/2, 
                                               fill=WRITER_COLOR, outline="white", tags="wal_block")
        self.wal_blocks.append(rect_id)

    def clear_wal_blocks(self):
        for bid in self.wal_blocks:
            self.canvas.delete(bid)
        self.wal_blocks = []

    # --- Simulation Control ---

    def start_simulation(self):
        if self.running: return
        self.running = True
        self.start_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        
        threading.Thread(target=self.writer_loop, daemon=True).start()
        threading.Thread(target=self.reader_loop, daemon=True).start()
        
        # Start animation loop
        self.update_animations()

    def stop_simulation(self):
        self.running = False
        self.start_btn.config(state=tk.NORMAL)
        self.stop_btn.config(state=tk.DISABLED)

    def writer_loop(self):
        conn = self.db_manager.get_connection()
        while self.running:
            time.sleep(random.uniform(0.8, 1.5))
            
            # Anim start
            anim_id = str(random.random())
            self.msg_queue.put(("anim_start_write", anim_id))
            
            try:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO data (value) VALUES (?)", (f"Row {time.time()}",))
                time.sleep(0.4) # Simulate write effort
                conn.commit()
                
                self.msg_queue.put(("anim_end_write", anim_id))
                self.msg_queue.put(("write_done", None))
                
                # Checkpoint logic (simulated for visuals)
                # In real SQLite WAL, autocheckpoint happens at 1000 pages usually.
                # We simulate it for demo.
                # We don't actually need to call 'PRAGMA wal_checkpoint' to show the visual effect,
                # but let's just coordinate visuals.
            except Exception as e:
                print(f"Write Error: {e}")
        conn.close()

    def reader_loop(self):
        conn = self.db_manager.get_connection()
        while self.running:
            time.sleep(random.uniform(0.2, 0.6))
            
            anim_id = str(random.random())
            self.msg_queue.put(("anim_start_read", anim_id))
            
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM data")
                count = cursor.fetchone()[0]
                time.sleep(0.05)
                
                self.msg_queue.put(("anim_end_read", (anim_id, count)))
                self.msg_queue.put(("read_done", None))
            except Exception as e:
                print(f"Read Error: {e}")
        conn.close()

    def process_queue(self):
        try:
            while True:
                msg_type, data = self.msg_queue.get_nowait()
                
                if msg_type == "write_done":
                    self.total_writes += 1
                    self.write_stat_var.set(f"Writes: {self.total_writes}")
                    # Visual WAL Logic
                    self.add_visual_wal_block()
                    if len(self.wal_blocks) >= WAL_CAPACITY:
                        self.trigger_checkpoint_anim()
                
                elif msg_type == "read_done":
                    self.total_reads += 1
                    self.read_stat_var.set(f"Reads: {self.total_reads}")
                
                elif msg_type == "anim_start_write":
                    self.spawn_write_anim(data)
                elif msg_type == "anim_end_write":
                    self.finish_write_anim(data)
                elif msg_type == "anim_start_read":
                    self.spawn_read_anim(data)
                elif msg_type == "anim_end_read":
                    self.finish_read_anim(data[0], data[1])
                    
        except queue.Empty:
            pass
        
        self.root.after(50, self.process_queue)

    def trigger_checkpoint_anim(self):
        # Create an animation that moves all WAL blocks to Main DB
        # Then clears them
        self.animations.append({
            "type": "checkpoint",
            "stage": 0,
            "timer": 20 # frames duration
        })

    # --- Animation Engine ---
    def spawn_write_anim(self, anim_id):
        # Start: Writer Station
        # End: Next slot in WAL
        
        # Predict next slot
        idx = len(self.wal_blocks)
        if idx >= WAL_CAPACITY: idx = 0 # Overflow visual protection
        
        wal_w, wal_h = 140, 160
        slot_h = wal_h / WAL_CAPACITY
        target_y = (self.wal_y - wal_h/2) + (idx * slot_h) + (slot_h/2)
        target_x = self.wal_x
        
        self.animations.append({
            "id": anim_id,
            "type": "write_req",
            "x": 80, "y": self.ch/2, # Start at Writer
            "tx": target_x, "ty": target_y,
            "state": "moving_in",
            "obj_id": None
        })

    def finish_write_anim(self, anim_id):
        for anim in self.animations:
            if anim.get("id") == anim_id:
                anim["state"] = "committing"
                break

    def spawn_read_anim(self, anim_id):
        # Start: Reader Station
        # End: Center (scans both)
        self.animations.append({
            "id": anim_id,
            "type": "read_req",
            "x": self.cw - 80, "y": self.ch/2,
            "tx": self.cw / 2, "ty": self.ch/2, # Center
            "state": "moving_in",
            "obj_id": None
        })

    def finish_read_anim(self, anim_id, count):
        for anim in self.animations:
            if anim.get("id") == anim_id:
                anim["state"] = "returning"
                anim["tx"] = self.cw - 80
                anim["ty"] = self.ch/2
                anim["result"] = count
                break

    def update_animations(self):
        to_remove = []
        
        for anim in self.animations:
            # Checkpoint Animation (Special Case)
            if anim["type"] == "checkpoint":
                anim["timer"] -= 1
                if anim["timer"] > 10:
                    # Phase 1: Flash WAL blocks
                    for bid in self.wal_blocks:
                        self.canvas.itemconfig(bid, fill="white")
                elif anim["timer"] > 0:
                    # Phase 2: Move to DB (Visual simulation)
                    # Just flash DB
                    self.canvas.itemconfig("static", fill=DB_COLOR) # Hacky, redraws outline? No.
                    # Draw a temporary overlay on DB
                    if not anim.get("overlay"):
                         cx, cy = self.cw/2, self.ch/2
                         anim["overlay"] = self.canvas.create_text(cx, self.db_y, text="CHECKPOINT!", fill="yellow", font=("bold", 16))
                else:
                    # Finish
                    self.clear_wal_blocks()
                    if anim.get("overlay"): self.canvas.delete(anim["overlay"])
                    to_remove.append(anim)
                continue

            # Standard Animations
            if anim["obj_id"] is None:
                r = 10
                color = WRITER_COLOR if anim["type"] == "write_req" else READER_COLOR
                anim["obj_id"] = self.canvas.create_oval(anim["x"]-r, anim["y"]-r, anim["x"]+r, anim["y"]+r, fill=color, outline="white", width=2)
                
                # Label for scanning
                if anim["type"] == "read_req":
                    anim["scan_beam"] = self.canvas.create_line(anim["x"], anim["y"]-20, anim["x"], anim["y"]+20, fill="cyan", width=3, state="hidden")

            # Movement Logic
            speed = 15 if anim["type"] == "read_req" else 8
            if anim["state"] == "moving_in":
                dx = anim["tx"] - anim["x"]
                dy = anim["ty"] - anim["y"]
                dist = math.hypot(dx, dy)
                
                if dist < speed:
                    anim["x"], anim["y"] = anim["tx"], anim["ty"]
                    
                    if anim["type"] == "read_req":
                        # Scan Effect
                        self.canvas.itemconfig(anim["scan_beam"], state="normal")
                        self.canvas.coords(anim["scan_beam"], anim["x"], self.wal_y - 80, anim["x"], self.db_y + 60)
                        # Make beam scan left/right a bit
                        offset = math.sin(time.time() * 10) * 20
                        self.canvas.move(anim["scan_beam"], offset, 0)
                        
                    elif anim["type"] == "write_req":
                        # Pulse
                        pass
                else:
                    anim["x"] += (dx / dist) * speed
                    anim["y"] += (dy / dist) * speed
            
            elif anim["state"] == "committing":
                # Convert to block (handled by main loop adding visual block), so just disappear
                to_remove.append(anim)
                
            elif anim["state"] == "returning":
                if anim.get("scan_beam"): self.canvas.delete(anim["scan_beam"])
                
                dx = anim["tx"] - anim["x"]
                dy = anim["ty"] - anim["y"]
                dist = math.hypot(dx, dy)
                
                if dist < speed:
                    # Show result
                    self.canvas.create_text(anim["x"], anim["y"] - 25, text=str(anim["result"]), fill=TEXT_COLOR, font=("bold", 12))
                    to_remove.append(anim)
                else:
                    anim["x"] += (dx / dist) * speed
                    anim["y"] += (dy / dist) * speed

            # Update coords
            if anim.get("obj_id"):
                r = 10
                self.canvas.coords(anim["obj_id"], anim["x"]-r, anim["y"]-r, anim["x"]+r, anim["y"]+r)
            
        # Cleanup
        for anim in to_remove:
            if anim.get("obj_id"): self.canvas.delete(anim["obj_id"])
            if anim.get("scan_beam"): self.canvas.delete(anim["scan_beam"])
            if anim in self.animations: self.animations.remove(anim)

        if self.running:
            self.root.after(20, self.update_animations)

if __name__ == "__main__":
    root = tk.Tk()
    app = App(root)
    root.mainloop()
