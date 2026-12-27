"""After textures*.cjs: cut the pictures to the sizes scene.py expects and add the till's screen."""
import shutil
from PIL import Image
S='../../frontend/site/assets/shots/retail-pos-%s-1440.webp'
def cut(f,h):a=Image.open(f).convert('RGB');a.crop((0,0,a.width,h)).save(f)
cut('tx/receipt.png',1500);cut('tx/keypad.png',590);cut('tx-en/receipt.png',1500)
for n in('note20','note10','note5','note1','coin','keypad','logo'):shutil.copy(f'tx/{n}.png','tx-en/')
for l,d in(('ar','tx'),('en','tx-en')):Image.open(S%l).convert('RGB').save(d+'/screen.png')
