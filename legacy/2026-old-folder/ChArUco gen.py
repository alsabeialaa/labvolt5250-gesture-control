import cv2
from cv2 import aruco

# 1. Choose the ArUco dictionary
# 5x5 grid for the markers, pulling from a pool of 100 unique IDs
dictionary = aruco.getPredefinedDictionary(aruco.DICT_5X5_100)

# 2. Define the physical dimensions
columns = 7
rows = 5
square_length = 0.04  # 4 cm (0.04 meters)
marker_length = 0.02  # 2 cm (0.02 meters) - must be strictly smaller than square_length

# 3. Create the board object
# Note: For OpenCV 4.7+, the syntax is CharucoBoard((cols, rows), square_len, marker_len, dict)
board = aruco.CharucoBoard((columns, rows), square_length, marker_length, dictionary)

# 4. Generate the image in high resolution
# Width and height in pixels (2000x1500 gives a crisp print)
image_size = (2000, 1500)
board_image = board.generateImage(image_size)

# 5. Save the image
cv2.imwrite('charuco_board_high_res.png', board_image)
print("Success! charuco_board_high_res.png has been saved to your folder.")