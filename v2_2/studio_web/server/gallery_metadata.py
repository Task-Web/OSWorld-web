"""Read colour-profile metadata without converting source bytes or pixels."""
import io
from PIL import ImageCms


def colour_metadata(image):
    profile=image.info.get('icc_profile')
    if profile:
        try:
            wrapped=ImageCms.ImageCmsProfile(io.BytesIO(profile))
            name=ImageCms.getProfileDescription(wrapped).strip().replace('\x00','')[:200]
            lowered=name.lower()
            space='sRGB' if 'srgb' in lowered else 'Adobe RGB' if 'adobe' in lowered and 'rgb' in lowered else name or 'Embedded ICC profile'
            return {'color_space':space,'icc_profile_name':name,'icc_profile_valid':True,'image_mode':image.mode}
        except (OSError,ValueError,TypeError):
            return {'color_space':'Unspecified','icc_profile_name':'Invalid embedded profile','icc_profile_valid':False,'image_mode':image.mode}
    exif=image.getexif();tag=exif.get(40961)
    if tag is None:
        try:tag=exif.get_ifd(34665).get(40961)
        except (KeyError,TypeError,ValueError):tag=None
    return {'color_space':{1:'sRGB',2:'Adobe RGB',65535:'Uncalibrated'}.get(tag,'Unspecified'),'icc_profile_name':'','icc_profile_valid':None,'image_mode':image.mode}
