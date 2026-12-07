"""Low-memory original graphic passport, no network, fonts or external assets bundled."""
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from evolution import ITEMS


def passport(p, inventory, supporter=False):
    im=Image.new('RGB',(960,540),'#101426'); d=ImageDraw.Draw(im)
    def text(x,y,s,size=24,color='#dfe6ff'):
        f=ImageFont.load_default(size=size)
        d.text((x,y),str(s),font=f,fill=color)
    frame=next((x['item'] for x in inventory if x['equipped'] and ITEMS[x['item']]['slot']=='frame'),None)
    palette=['#7167e5','#5bc1cf','#b0d7fa','#ef826b','#edbd78','#8fe0a2','#98a9f6','#e8a4df','#b7a2ef','#f2d074']
    accent=palette[ITEMS[frame]['planet']] if frame else '#7167e5'
    d.rounded_rectangle((24,24,936,516),radius=30,outline=accent,width=6 if frame else 3,fill='#171d35')
    for i in range(35):
        x=510+(i*113)%390; y=65+(i*71)%410
        d.ellipse((x,y,x+2,y+2),fill='#8195d1')
    d.ellipse((655,110,855,310),fill='#222c58',outline='#9188fb',width=3)
    d.ellipse((682,137,828,283),outline='#5969b6',width=2)
    d.arc((612,177,898,243),195,355,fill='#d4c7ff',width=4)
    d.arc((612,177,898,243),15,175,fill='#d4c7ff',width=4)
    d.line((755,172,755,248),fill='#c9d4ff',width=3); d.line((717,210,793,210),fill='#c9d4ff',width=3)
    text(55,51,'TG UNIVERSE  /  EVOLUTION',27,'#a9a0ff')
    text(55,110,'UNIVERSE PASSPORT',36)
    text(55,163,f'PLAYER #{p["id"]:06d}',30,'#a9b9e8')
    text(55,223,f'LEVEL {1+p["xp"]//100}     XP {p["xp"]}',30)
    d.rounded_rectangle((55,274,530,288),radius=7,fill='#343d60')
    if p['xp']%100: d.rounded_rectangle((55,274,55+int(475*(p['xp']%100)/100),288),radius=7,fill='#a59bff')
    text(55,315,f'U-COINS {p["coins"]}    WINS {p["wins"]}',28)
    text(55,369,f'COLLECTION {len(inventory)}/50',24,'#a9b9e8')
    equipped=sum(x['equipped'] for x in inventory)
    text(55,411,f'EQUIPPED {equipped}/5',22,'#a9b9e8')
    text(650,365,'FOUNDER' if p['id']<=1000 else 'EXPLORER',24,'#e8c87d')
    if supporter: text(650,408,'SUPPORTER',22,'#e8c87d')
    if p['badge']: text(650,448,'SCOUT BADGE',20,'#a9b9e8')
    b=BytesIO(); im.save(b,format='PNG'); return b.getvalue()
