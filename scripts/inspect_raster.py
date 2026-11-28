import rasterio

RASTER_PATH = "data/ortho_blessem_20210718_mask_v.01.24.tif"

with rasterio.open(RASTER_PATH) as src:
    print("=== RASTER INFORMATION ===")
    print(f"Width: {src.width}")
    print(f"Height: {src.height}")
    print(f"Bands: {src.count}")
    print(f"CRS: {src.crs}")
    print(f"Resolution: {src.res}")
    print(f"Bounds: {src.bounds}")
    print(f"Data type: {src.dtypes}")
    print(f"NoData: {src.nodata}")

    # Read only a small sample, not the entire raster
    sample = src.read(1, window=((0, 1000), (0, 1000)))

    print("\n=== SAMPLE ===")
    print(f"Shape: {sample.shape}")
    print(f"Unique values: {set(sample.flatten().tolist())}")
