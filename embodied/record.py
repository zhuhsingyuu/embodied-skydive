"""Two synchronized simulation cameras, captured in simulation time."""

import json

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont


class Recorder:
    def __init__(self, table, directory, backend):
        self.table = table
        self.next_time = table.d.time
        self.backend = "Offline rules" if backend == "local" else "DeepSeek Flash"
        self.video = imageio_ffmpeg.write_frames(
            str(directory / "replay.mp4"),
            (768, 384),
            fps=10,
            codec="libx264",
            output_params=["-movflags", "+faststart", "-threads", "2"],
        )
        self.video.send(None)
        self.message = "Ready"
        self.recalled = ""
        self.bold = ImageFont.truetype("DejaVuSans-Bold.ttf", 17)
        self.label = ImageFont.truetype("DejaVuSans.ttf", 14)

    def event(self, name, data):
        if name == "stage":
            self.message = "Setup   /   Record the origin and move the block to center"
        if name == "goal":
            self.message = "New instruction   /   " + (
                "Return to origin"
                if "原位" in data["instruction"]
                else "Move the block"
            )
        if name == "recall":
            self.recalled = "Origin   " + (data["origin"] or "unknown")
        if name == "action":
            cmd = json.loads(data["command"])
            self.message = {
                "pick": "Pick up the red block",
                "place": "Move to pad " + cmd.get("pad", ""),
                "ask": "Hold and request clarification",
                "done": "Check placement",
            }[cmd["verb"]]
            if self.recalled and cmd["verb"] == "place":
                self.message = "Redirect   /   Return to pad " + cmd["pad"]
        if name == "finish":
            if data["passed"] and data["placed"]:
                self.message = f"Placed on {data['target']}   /   Center error {data['error_mm']:.2f} mm"
            elif data["passed"] and data["holding"]:
                self.message = "No release   /   Held for clarification"
            else:
                self.message = "Task incomplete"
            for _ in range(12):
                self.capture()

    def tick(self):
        if self.table.d.time + 1e-6 >= self.next_time:
            self.next_time += 0.1
            self.capture()

    def capture(self):
        img = Image.new("RGB", (768, 384), "#101d2c")
        img.paste(self.table.composite(), (0, 43))
        draw = ImageDraw.Draw(img)
        draw.text((16, 11), "Embodied MiniSkydive", font=self.bold, fill="#f5faff")
        draw.text(
            (751, 14),
            f"MuJoCo    /    {self.backend}    /    {self.table.d.time:05.2f} s",
            font=self.label,
            fill="#c2d4e5",
            anchor="ra",
        )
        draw.text((16, 348), self.message, font=self.label, fill="#f5faff")
        draw.text(
            (751, 348), self.recalled, font=self.label, fill="#67e3c3", anchor="ra"
        )
        self.video.send(img.tobytes())

    def close(self):
        self.video.close()
