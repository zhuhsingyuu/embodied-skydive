# Attribution and scope

[Embodied Skydive](../README.en.md) distributes its original code under [Apache-2.0](../LICENSE). Retain the [notice](../NOTICE) and applicable copyright statements when redistributing. Separate dependencies, model weights, simulator assets, trademarks and hosted services remain subject to their own terms.

| Component | How this project uses it |
| --- | --- |
| [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive/tree/24587d43faf23d546231d3b5f1cf4940358043d8) | The main setup fetches a pinned Apache-2.0 revision for frame types, transport and the original runtime. Its license remains in the downloaded directory. |
| [MuJoCo](https://github.com/google-deepmind/mujoco) | Simulation, rendering and contact dynamics. The Cartesian tabletop scene is defined in this repository. |
| [robosuite](https://github.com/ARISE-Initiative/robosuite/tree/v1.4.1) | Optional Stack and TwoArmLift scenes, robot assets, controllers and task success checks. Videos and previews show simulated evaluations. |
| [Vosk](https://alphacephei.com/vosk/models) | Optional Mandarin recognizer. The setup downloads model-small-cn-0.22 separately. |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) | Optional synthesis of local test fixtures with the [Huayan voice pack](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models). The model card lists the dataset license as unknown. No speech weights or generated audio are redistributed. |
| [Alibaba Cloud Model Studio](https://www.alibabacloud.com/en/product/modelstudio) | Optional paid inference. No model weights or API credentials are distributed. |

The [comparison notes](coverage.md) describe related projects and which tasks were run independently. This project does not claim affiliation with the providers or a reproduction of their complete systems.

The extended experiments use [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO/tree/8f1084e3132a39270c3a13ebe37270a43ece2a01) tasks and the [Gym humanoid](https://github.com/openai/gym/blob/0.26.2/gym/envs/mujoco/assets/humanoid.xml) with a fixed torso. Both are installed separately. The Huayan model card lists the dataset license as unknown. Neither the voice pack nor the synthesized audio is redistributed here.
