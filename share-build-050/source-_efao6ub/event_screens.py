"""Local screenshot anchors for explicitly approved event screens; no input IO."""
from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image
from fast_detector import FastDetector
from shinchan_auto import Bounds, Detection

# Filename, source browser crop, confirmed column, independent artwork anchors,
# and the visible control. Coordinates are normalized within the game column.
SCREENS = {
 'share_close_compact': ('12a83f63-82ce-4ddb-9a67-b5a133086ad6', (1273,0,1910,1029), (68,572),
                         ((.44,.495,.56,.53),(.288,.547,.706,.60)), (.745,.499,.783,.523)),
 'promo_decline': ('9e1de482-0fea-4aa7-9254-666561f10634', (1274,0,1908,1031), (68,572),
                    ((.23,.14,.78,.398),(.30,.48,.70,.63)), (.52,.842,.88,.9)),
 'train_close_brave': ('9e1de482-0fea-4aa7-9254-666561f10634', (634,0,1274,1031), (57,584),
                       ((.25,.159,.74,.24),(.34,.521,.65,.64)), (.438,.921,.562,.987)),
 'train_close': ('b421b84c-7437-4aef-b374-7f6291a009a8', (1280,0,1920,1029), (68,572),
                 ((.24,.195,.75,.271),(.34,.535,.65,.66)), (.438,.923,.562,.987)),
 'share_close': ('4648577d-2f94-443c-bebd-0633943cbea2', (955,0,1912,1019), (239,720),
                 ((.43,.495,.57,.526),(.22,.56,.77,.625)), (.825,.495,.867,.529)),
 'facebook_dismiss': ('9f337145-e4a4-4c43-a86e-7d51ba459e3e', (952,0,1906,1018), (240,721),
                      ((.12,.214,.86,.346),(.28,.48,.79,.69)), (.46,.98,.54,.993)),
 'character_close': ('908d84bd-f412-479c-9836-96ad65eb2be1', (638,0,1278,1028), (68,572),
                     ((.32,.188,.69,.214),(.34,.851,.78,.891)), (.44,.924,.56,.987)),
 'collection_close': ('3f17a5fa-1d16-432d-a000-d0ef071cc13f', (860,0,1498,1016), (67,571),
                      ((.23,.145,.78,.262),(.30,.290,.71,.309)), (.447,.94,.557,.995)),
 'card_claim': ('9c9f797d-159d-4f95-aad3-2049c64d6609', (0,0,640,1032), (68,572),
                ((.22,.14,.80,.26),(.33,.26,.68,.285)), (.31,.895,.69,.95)),
 'flight_intro': ('803059ab-03bc-4848-abe0-cbea90b90546', (638,0,1278,1026), (68,572),
                  ((.16,.19,.86,.35),(.27,.40,.73,.60)), (.34,.88,.66,.915)),
 'flight_start': ('bff201c5-2a55-44ce-a1c1-e2a7bdc48d12', (0,0,640,1032), (68,572),
                  ((.32,.61,.84,.67),(.36,.75,.78,.81)), (.34,.825,.66,.975)),
 'flight_claim': ('2520cb7e-cacc-4413-bc02-3f5c75a285fb', (0,0,640,1032), (68,572),
                  ((.25,.30,.77,.42),(.37,.49,.63,.59)), (.33,.817,.67,.868)),
 'flight_claim_large': ('6ba2e369-6fdc-49ee-b4b4-52727b1e2672', (1278,0,1918,1034), (69,573),
                        ((.25,.30,.77,.42),(.37,.49,.63,.59)), (.31,.81,.69,.872)),
 'album_confirm': ('d4540896-25fa-473c-9190-b248020dceca', (0,0,640,1032), (57,584),
                   ((.25,.19,.75,.30),(.30,.62,.78,.66)), (.32,.79,.68,.845)),
 'album_help_close': ('9aaca8c8-1f8d-4f48-bd60-b65220df0a9d', (0,0,640,1032), (57,584),
                      ((.36,.34,.65,.366),(.38,.51,.79,.575)), (.448,.905,.552,.956)),
 'album_close': ('deeb4f05-b34a-4be6-b65c-bf4d7817c505', (0,0,640,1032), (57,584),
                 ((.46,.12,.83,.18),(.20,.88,.84,.905)), (.448,.928,.552,.977)),
}
# Visual variants share the controller state, including the flight wait lock.
EVENT_NAMES={'flight_claim_large':'flight_claim','train_close_brave':'train_close',
             'share_close_compact':'share_close'}
EVENT_ACTIONS={'known_'+EVENT_NAMES.get(name,name):EVENT_NAMES.get(name,name) for name in SCREENS}

def patch(image,bounds,rect,shift=0):
 h=image.shape[0]
 x1,y1,x2,y2=rect
 box=(round(bounds.left+x1*bounds.width),round((y1+shift)*h),
      round(bounds.left+x2*bounds.width),round((y2+shift)*h))
 if box[0]<0 or box[1]<0 or box[2]>image.shape[1] or box[3]>h:
  return None
 return np.asarray(Image.fromarray(image[box[1]:box[3],box[0]:box[2]]).resize((64,32),Image.Resampling.BILINEAR)).astype(np.int16)

@lru_cache(maxsize=1)
def references():
 with np.load(Path(__file__).parent/'assets'/'event-references.npz', allow_pickle=False) as data:
  return {name: tuple(data[name]) for name in SCREENS if name in data}

class EventDetector(FastDetector):
 def commander_detect(self,img):
  bounds=self.commander_game_bounds(img)
  candidates=[bounds] if bounds.width>0 else []
  # The album hides the persistent edge used by the generic detector. A
  # centered proposal is NOT accepted unless all independent anchors match.
  h,w=img.shape[:2]
  width=round(h*527/1032)
  if 0<width<w:
   proposed=Bounds(round((w-width)/2),round((w+width)/2))
   if proposed not in candidates:
    candidates.append(proposed)
  artwork_bounds=None
  for candidate in candidates:
   for name,reference in references().items():
    _,source_crop,source_column,anchors,control=SCREENS[name]
    # Game content scales with its column width, not browser toolbar height.
    # Align its bottom edge so Chrome/Brave toolbars do not shift the artwork.
    ratio=(source_crop[3]-source_crop[1])/(source_column[1]-source_column[0])*candidate.width/img.shape[0]
    if abs(ratio-1)<.01:
     ratio=1 # Rounded column edges are not a toolbar/layout change.
    def mapped(rect):
     x1,y1,x2,y2=rect
     return x1,1+(y1-1)*ratio,x2,1+(y2-1)*ratio
    rectangles=tuple(mapped(rect) for rect in (*anchors,control))
    shifts=(0,-.005,.005,-.01,.01,-.02,.02,-.035,.035)
    if name=='flight_claim_large':
     # Browser/column rounding moves this compact button by 1-3 pixels.
     shifts=(0,-.001,.001,-.002,.002,-.003,.003)+shifts[1:]
    for shift in shifts:
     matched=True
     control_shift=shift
     for index,(rect,target) in enumerate(zip(rectangles,reference)):
      if index==len(anchors):
       artwork_bounds=candidate
      fresh=patch(img,candidate,rect,shift)
      # Intro text can move a couple of pixels independently of the artwork.
      if name=='flight_intro' and index==len(anchors):
       for offset in (0,-.002,.002):
        fresh=patch(img,candidate,rect,shift+offset)
        if fresh is not None and float(np.abs(fresh-target).mean())<=16:
         control_shift=shift+offset
         break
      if fresh is None or float(np.abs(fresh-target).mean())>16:
       matched=False
       break
     if not matched:
      continue
     x1,y1,x2,y2=rectangles[-1];h=img.shape[0]
     roi=(round(candidate.left+x1*candidate.width),round((y1+control_shift)*h),
          round(candidate.left+x2*candidate.width),round((y2+control_shift)*h))
     x,y=(roi[0]+roi[2])//2,(roi[1]+roi[3])//2
     self.last_bounds=candidate
     action_name=EVENT_NAMES.get(name,name)
     return Detection('known_'+action_name,.98,(('click',x,y,action_name),),
                      reason='independent event artwork and visible control matched',
                      rois=((name,*roi),))
  if artwork_bounds is not None:
   self.last_bounds=artwork_bounds
   return Detection('wait',reason='known event artwork visible; control not confirmed')
  return super().commander_detect(img)
