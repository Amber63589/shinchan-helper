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
 'collection_close_current': ('26e62c15-2394-4fd3-9b6f-1a379b25ce91', (1278,0,1918,1020), (68,572),
                      ((.23,.13,.78,.265),(.30,.286,.71,.306)), (.44,.933,.56,.994)),
 'expression_close': ('e7c11be9-9700-4225-ade2-3ed2594edc46', (1275,0,1912,1029), (68,572),
                      ((.30,.580,.70,.615),(.04,.526,.96,.572)), (.438,.923,.562,.987)),
 'ninja_running': ('ninja-running-firefox', (0,0,572,1039), (24,549),
                    ((.32,.107,.69,.19),), (.38,.75,.62,.85)),
 'wheel_start': ('77e5fc66-b141-4cbd-8c4d-41cc44af4ef4', (590,0,1230,1031), (68,572),
                    ((.435,.135,.565,.215),(.44,.351,.56,.411)), (.43,.755,.57,.825)),
 'bus_advance': ('dad0269c-6688-4c25-8de7-413172f47315', (1271,0,1905,1031), (53,576),
                    ((.44,.24,.60,.274),(.23,.754,.80,.81)), (.42,.48,.58,.58)),
 'misae_reward': ('b8b09f8f-ca7e-4bb7-b929-6c0a1fb70033', (1276,0,1904,1027), (57,584),
                    ((.11,.181,.44,.264),(.435,.243,.59,.274)), (.42,.48,.58,.58)),
 'card_claim_horizontal': ('b814ebc4-969e-45cf-8bc3-0483f33fd75e', (637,0,1277,1008), (68,572),
                    ((.22,.15,.80,.27),(.33,.27,.68,.30)), (.31,.91,.69,.974)),
 'hiroshi_reward': ('9e49164b-cbc7-41f1-a4df-fd5ffa0d10ac', (636,0,1275,1031), (56,583),
                    ((.11,.181,.44,.264),(.435,.243,.59,.274)), (.42,.48,.58,.58)),
 'card_claim_two': ('43554817-7679-452c-a7ba-2807bf4d8e8b', (1280,0,1920,1028), (68,572),
                    ((.22,.14,.80,.26),(.33,.26,.68,.285)), (.31,.895,.69,.95)),
 'share_close_compact': ('12a83f63-82ce-4ddb-9a67-b5a133086ad6', (1273,0,1910,1029), (68,572),
                         ((.44,.495,.56,.53),(.288,.547,.706,.60)), (.745,.499,.783,.523)),
 'promo_decline': ('9e1de482-0fea-4aa7-9254-666561f10634', (1274,0,1908,1031), (68,572),
                    ((.23,.14,.78,.398),(.30,.48,.70,.63)), (.52,.842,.88,.9)),
 'promo_abandon_confirm': ('promo-abandon-confirm',
                    (0,0,962,1012), (242,720),
                    ((.34,.397,.67,.44),(.16,.486,.84,.526)), (.515,.696,.78,.753)),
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
             'collection_close_current':'collection_close',
             'share_close_compact':'share_close','card_claim_two':'card_claim',
             'card_claim_horizontal':'card_claim'}
EVENT_ACTIONS={'known_'+EVENT_NAMES.get(name,name):EVENT_NAMES.get(name,name)
              for name in SCREENS if name not in {'hiroshi_reward','misae_reward','bus_advance','ninja_running','expression_close'}}

def _build_shifts(name):
 shifts=(0,-.005,.005,-.01,.01,-.02,.02,-.035,.035)
 if name in {'flight_claim_large','hiroshi_reward','misae_reward','card_claim_horizontal','wheel_start','expression_close','collection_close_current'}:
  # Browser/column rounding moves compact controls/headings by 1-3 pixels.
  shifts=(0,-.001,.001,-.002,.002,-.003,.003)+shifts[1:]
 if name in {'hiroshi_reward','misae_reward','bus_advance','wheel_start'}:
  # GetWindowRect includes invisible borders: the real captured height can
  # differ from the visible screenshot. Keep all artwork checks and cover
  # the gaps between coarse shifts rather than weakening image matching.
  shifts=tuple(dict.fromkeys(shifts+tuple(offset/2000
                for distance in range(1,71) for offset in (-distance,distance))))
 return shifts

_SHIFTS = {name: _build_shifts(name) for name in SCREENS}
_SHIFTS_ARR = {name: np.array(vals, dtype=np.float64) for name, vals in _SHIFTS.items()}

# Coarse 8x16 (128-point) NumPy pre-filter indices into the 32x64 reference patch.
_COARSE_Y = np.array([1, 5, 9, 13, 18, 22, 26, 30], dtype=np.intp)
_COARSE_X = np.array([1, 5, 9, 13, 17, 21, 25, 29, 34, 38, 42, 46, 50, 54, 58, 62], dtype=np.intp)
_COARSE_YF = (_COARSE_Y + 0.5) / 32.0
_COARSE_XF = (_COARSE_X + 0.5) / 64.0


def _matching_shifts(image, bounds, rect, shifts, shifts_arr, target_coarse):
 """Vectorized NumPy 8x16 pre-filter across all shifts at once; preserves exact PIL match."""
 h, w = image.shape[:2]
 x1, y1, x2, y2 = rect
 bx1 = round(bounds.left + x1 * bounds.width)
 bx2 = round(bounds.left + x2 * bounds.width)
 if bx1 < 0 or bx2 > w or bx2 <= bx1:
  return ()
 by1 = np.rint((y1 + shifts_arr) * h).astype(np.intp)
 by2 = np.rint((y2 + shifts_arr) * h).astype(np.intp)
 valid = (by1 >= 0) & (by2 <= h) & (by2 > by1)
 if not valid.any():
  return ()
 valid_idx = np.flatnonzero(valid)
 v_by1 = by1[valid_idx]
 v_by2 = by2[valid_idx]
 ys = np.minimum(v_by1[:, None] + ((v_by2 - v_by1)[:, None] * _COARSE_YF[None, :]).astype(np.intp), (v_by2 - 1)[:, None])
 xs = np.minimum(bx1 + ((bx2 - bx1) * _COARSE_XF).astype(np.intp), bx2 - 1)
 samples = image[ys[:, :, None], xs[None, None, :]].astype(np.int16)
 diffs = np.abs(samples - target_coarse[None, :, :, :]).mean(axis=(1, 2, 3))
 passed = valid_idx[diffs <= 30.0]
 return tuple(shifts[i] for i in passed)


def patch(image,bounds,rect,shift=0,*,prepared=None):
 h=image.shape[0]
 x1,y1,x2,y2=rect
 box=(round(bounds.left+x1*bounds.width),round((y1+shift)*h),
      round(bounds.left+x2*bounds.width),round((y2+shift)*h))
 if box[0]<0 or box[1]<0 or box[2]>image.shape[1] or box[3]>h:
  return None
 cropped=(prepared.crop(box) if prepared is not None else
          Image.fromarray(image[box[1]:box[3],box[0]:box[2]]))
 return np.asarray(cropped.resize((64,32),Image.Resampling.BILINEAR)).astype(np.int16)

@lru_cache(maxsize=1)
def references():
 with np.load(Path(__file__).parent/'assets'/'event-references.npz', allow_pickle=False) as data:
  return {name: tuple(data[name]) for name in SCREENS if name in data}

@lru_cache(maxsize=1)
def _coarse_references():
 return {
  name: tuple(ref[_COARSE_Y[:, None], _COARSE_X[None, :]].astype(np.int16) for ref in refs)
  for name, refs in references().items()
 }

class EventDetector(FastDetector):
 def commander_detect(self,img,skip_target_switch=False):
  bounds=self.commander_game_bounds(img)
  candidates=[bounds] if bounds.width>0 else []
  # The album hides the persistent edge used by the generic detector. A
  # centered proposal is NOT accepted unless all independent anchors match.
  h,w=img.shape[:2]
  prepared=None
  width=round(h*527/1032)
  if 0<width<w:
   proposed=Bounds(round((w-width)/2),round((w+width)/2))
   if proposed not in candidates:
    candidates.append(proposed)
  artwork_bounds=None
  coarse_refs=_coarse_references()
  allowed_names=getattr(self,'event_names',SCREENS)
  for candidate in candidates:
   for name,reference in references().items():
    if name not in allowed_names:
     continue
    _,source_crop,source_column,anchors,control=SCREENS[name]
    # Game content scales with its column width, not browser toolbar height.
    # Align its bottom edge so Chrome/Brave toolbars do not shift the artwork.
    ratio=(source_crop[3]-source_crop[1])/(source_column[1]-source_column[0])*candidate.width/h
    if abs(ratio-1)<.01:
     ratio=1 # Rounded column edges are not a toolbar/layout change.
    rectangles=tuple((x1,1+(y1-1)*ratio,x2,1+(y2-1)*ratio) for x1,y1,x2,y2 in (*anchors,control))
    shifts=_SHIFTS[name]
    candidate_shifts=_matching_shifts(img,candidate,rectangles[0],shifts,_SHIFTS_ARR[name],coarse_refs[name][0])
    for shift in candidate_shifts:
     if prepared is None:
      prepared=Image.fromarray(img)
     matched=True
     control_shift=shift
     for index,(rect,target) in enumerate(zip(rectangles,reference)):
      if (name == 'ninja_running' and index == len(anchors)
          and getattr(self,'ninja_title_observation',False)):
       break # Confirmed title is progress evidence, never input permission.
      if index==len(anchors):
       artwork_bounds=candidate
       if name == 'expression_close':
        # The title and paper anchors identify this sheet; the bottom X is
        # independently verified below by event_popup's red-cross/gold-ring
        # geometry. Requiring pixel similarity to its reference artwork here
        # rejects valid browser-rendering variants before that check can run.
        continue
      fresh=patch(img,candidate,rect,shift,prepared=prepared)
      # Intro text can move a couple of pixels independently of the artwork.
      if name in {'flight_intro','wheel_start'} and index==len(anchors):
       offsets=(0,-.002,.002) if name=='flight_intro' else (0,-.002,.002,-.005,.005)
       for offset in offsets:
        fresh=patch(img,candidate,rect,shift+offset,prepared=prepared)
        if fresh is not None and float(np.abs(fresh-target).mean())<=16:
         control_shift=shift+offset
         break
      # Reward cards ('GET!!' + '獎勵！' headers) can shift slightly in font
      # smoothing when a browser bookmarks bar shrinks column ratio (~0.90).
      # Keep the character artwork and dim blank-side backdrop checks strict.
      threshold = (20 if name in {'hiroshi_reward', 'misae_reward', 'bus_advance'}
                   and index < len(anchors) else 16)
      if fresh is None or float(np.abs(fresh-target).mean()) > threshold:
       matched=False
       break
     if not matched:
      continue
     x1,y1,x2,y2=rectangles[-1]
     roi=(round(candidate.left+x1*candidate.width),round((y1+control_shift)*h),
          round(candidate.left+x2*candidate.width),round((y2+control_shift)*h))
     x,y=(roi[0]+roi[2])//2,(roi[1]+roi[3])//2
     self.last_bounds=candidate
     if name == 'ninja_running':
      return Detection('ninja_running',.98,reason='confirmed ninja artwork matched; observation only')
     if name == 'expression_close':
      close=self.event_popup(img,candidate,bottom_center=True)
      if close is None:
       continue
      return Detection('safe_close_popup',.98,
                       tuple((kind,cx,cy,'safe_close') for kind,cx,cy,_ in close.actions),
                       reason='expression title, notebook binding and bottom red X matched',
                       rois=tuple(('safe_close',*box) for _,*box in close.rois))
     if name in {'hiroshi_reward','misae_reward','bus_advance'}:
      # Verify the card above, but dismiss on its dim right-lower backdrop.
      # Never fall back to clicking the card or underlying GO if it is obscured.
      side=(.84,1+(.73-1)*ratio,.88,1+(.75-1)*ratio)
      fresh=patch(img,candidate,side,control_shift,prepared=prepared)
      if fresh is None or float((fresh.max(axis=2)<155).mean())<.90:
       continue
      sx1,sy1,sx2,sy2=side
      roi=(round(candidate.left+sx1*candidate.width),round((sy1+control_shift)*h),
           round(candidate.left+sx2*candidate.width),round((sy2+control_shift)*h))
      x,y=(roi[0]+roi[2])//2,(roi[1]+roi[3])//2
      return Detection('reward_card_popup',.98,(('click',x,y,'reward_card'),),
                       reason='approved character prompt matched; dim side dismiss area verified',
                       rois=(('get_dismiss_side',*roi),))
     action_name=EVENT_NAMES.get(name,name)
     return Detection('known_'+action_name,.98,(('click',x,y,action_name),),
                      reason='independent event artwork and visible control matched',
                      rois=((name,*roi),))
  if artwork_bounds is not None:
   self.last_bounds=artwork_bounds
   return Detection('wait',reason='known event artwork visible; control not confirmed')
  if skip_target_switch:
   return FastDetector.commander_detect(self,img,skip_target_switch=True,bounds=bounds)
  return self._fallback_detect(img,bounds=bounds)

 def _fallback_detect(self,img,bounds=None):
  return super().commander_detect(img,bounds=bounds)


class NinjaDetector(EventDetector):
 """Ninja mode never proposes board, AUTO, purchase or sharing input."""
 ninja_title_observation=True
 event_names={'wheel_start','ninja_running'}
 def _fallback_detect(self,img,bounds=None):
  # Ninja needs only the existing verified reward layout, not board/ring scans.
  bounds=self.commander_game_bounds(img) if bounds is None else bounds
  self.last_bounds=bounds
  if bounds.width>0:
   h=img.shape[0]
   buttons=self.crop(img,int(bounds.left+bounds.width*.05),int(h*.86),
                     int(bounds.right-bounds.width*.05),int(h*.98))
   # Colour only gates the expensive classifier; it never authorizes input.
   if buttons.size:
    r,g,b=buttons.astype(np.int16).transpose(2,0,1)
    if ((r<90)&(g>160)&(b>210)).mean()>=.025:
     reward=self._known_event_panel(img,bounds)
     if reward is not None and reward.state=='reward_claim':
      return reward
  return Detection('wait',reason='ninja artwork or verified reward not visible')
 def commander_detect(self,img):
  result=super().commander_detect(img)
  if (result.state in {'known_wheel_start','ninja_running'} or
      (result.state=='reward_claim' and result.actions and
       all(action[3]=='blue_claim' for action in result.actions))):
   return result
  return Detection('wait',reason='ninja mode: waiting for verified wheel or blue claim')
