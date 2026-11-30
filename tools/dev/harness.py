# Runs the real rover_brain.py --portal against the fakes (started by run_fake_robot.sh).
import sys, os, importlib.util
REPO = os.environ['REPO']; W = os.environ['W']
sys.path.insert(0, REPO)
spec = importlib.util.spec_from_file_location('rb', os.path.join(REPO, 'rover_brain.py'))
rb = importlib.util.module_from_spec(spec); spec.loader.exec_module(rb)
rb.SERIAL_PORT = open(os.path.join(W, 'pty.txt')).read().strip()
def fake_vision(prompt, jpegs):            # stands in for Gemini vision in the look-around scan
    open(os.path.join(W, 'vision_prompt.txt'), 'w').write(f'{len(jpegs)} images\n' + prompt)
    return ("Front: a person looking at the camera.\nLeft: an open doorway.\nNo hazards seen. Most open: left.\n"
            "SAY: How delightful, I can see someone in front of me. The doorway to the left is clear.", 'gemini (fake)')
rb._vision_ai = fake_vision
sys.argv = ['rover_brain.py', '--portal']
rb.main()
