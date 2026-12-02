"""Shared Figure 2/3 palette transformation; hue, HSV value and alpha preserved."""
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import rgb_to_hsv, hsv_to_rgb, to_rgb, ListedColormap

def soften(colour, factor=.88):
    hsv = rgb_to_hsv(np.asarray(to_rgb(colour)))
    hsv[1] *= factor
    return tuple(hsv_to_rgb(hsv))

def cost_colormap():
    rgba = plt.get_cmap('plasma')(np.linspace(0, .9, 256))
    hsv = rgb_to_hsv(rgba[:, :3])
    hsv[:, 1] *= .88
    rgba[:, :3] = hsv_to_rgb(hsv)
    return ListedColormap(rgba, name='plasma_0_90_s088')
