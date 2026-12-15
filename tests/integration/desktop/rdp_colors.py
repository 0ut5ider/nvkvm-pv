# ABOUTME: Show an alternating color on each remote space key.
# ABOUTME: Log received keys for comparison with the client captures.
import gi
gi.require_version("Gtk","3.0")
from gi.repository import Gtk, Gdk

window = Gtk.Window(title="GPU desktop response")
window.set_default_size(1100, 600)
label = Gtk.Label()
label.set_name("trial")
window.add(label)
style = Gtk.CssProvider()
label.get_style_context().add_provider(style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
count = 0

def paint():
    color = "#2060e0" if count % 2 == 0 else "#f06020"
    style.load_from_data(f"#trial {{background-color: {color}; color: white; font-size: 32px;}}".encode())
    label.set_label(f"Remote input {count}")
    print(count, color, flush=True)

def key(widget, event):
    global count
    print('key',event.keyval,flush=True)
    if event.keyval == Gdk.KEY_space:
        count += 1
        paint()
        return True
    return False

window.connect("key-press-event", key)
window.connect("destroy", Gtk.main_quit)
paint()
window.show_all()
window.fullscreen()
Gtk.main()
