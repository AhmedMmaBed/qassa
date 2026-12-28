import subprocess as P,sys,os
from PIL import Image,ImageFilter
X,Y=round(.08*1200),round((1-.91)*750)
if 'en' in sys.argv:
    os.makedirs('fo',exist_ok=True)
    for f in sorted(os.listdir('fe')):
        a=Image.open('fr/'+f).convert('RGB');e=Image.open('fe/'+f).convert('RGB')
        m=Image.new('L',e.size,0);m.paste(255,(8,8,e.width-8,e.height-8));a.paste(e,(X,Y),m.filter(ImageFilter.GaussianBlur(4)));a.save('fo/'+f)
O=os.path.dirname(os.path.abspath(__file__))+'/../../frontend/site/assets/drawer/';os.makedirs(O,exist_ok=True)
for l,d in(('ar','fr'),('en','fo')):
    if l not in sys.argv:continue
    for i,f in enumerate(('a00','a35','b65')):Image.open(f'{d}/{f}.png').convert('RGB').save(O+f'step{i}-{l}.webp',quality=80,method=6)
    for i,c in((1,'a'),(2,'b')):
        s=['ffmpeg','-y','-v','error','-framerate','24','-i',f'{d}/{c}%02d.png','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709']
        P.run(s+['-c:v','libx264','-preset','veryslow','-crf','23','-movflags','+faststart',O+f'film{i}-{l}.mp4'],check=True)
        P.run(s+['-c:v','libvpx-vp9','-crf','32','-b:v','0','-row-mt','1',O+f'film{i}-{l}.webm'],check=True)
P.run(['ls','-la',O])
