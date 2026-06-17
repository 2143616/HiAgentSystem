import cv2
import os


def reencode_videos_in_directory(directory_path):
    # 获取目录下的所有mp4文件
    mp4_files = [f for f in os.listdir(directory_path) if f.endswith('.mp4')]

    for mp4_file in mp4_files:
        input_path = os.path.join(directory_path, mp4_file)
        output_path = os.path.join(directory_path, 'reencoded_' + mp4_file)

        # 打开视频文件
        cap = cv2.VideoCapture(input_path)

        # 获取视频的基本属性
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS)

        # 设置fourcc
        fourcc = cv2.VideoWriter_fourcc(*'avc1')
        out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

        while True:
            ret, frame = cap.read()
            if not ret:
                break
            out.write(frame)

        cap.release()
        out.release()


# 使用函数
path = 'test'  # 请替换为你的目录路径
reencode_videos_in_directory(path)
