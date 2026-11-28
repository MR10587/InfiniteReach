import rasterio
import matplotlib.pyplot as plt

RASTER_PATH = "data/ortho_blessem_20210718_mask_v.01.24.tif"

with rasterio.open(RASTER_PATH) as src:
    # Read a smaller version of the complete raster
    mask = src.read(
        1, out_shape=(1000, 1000), resampling=rasterio.enums.Resampling.nearest
    )

plt.figure(figsize=(10, 10))

plt.imshow(mask, cmap="Blues", vmin=0, vmax=1)

plt.title("Blessem Flood Mask")
plt.xlabel("Pixel column")
plt.ylabel("Pixel row")

plt.colorbar(label="Flood class")

plt.savefig("outputs/flood_mask_preview.png", dpi=150, bbox_inches="tight")

plt.show()
