document.addEventListener("DOMContentLoaded", () => {
  const eyes = document.querySelectorAll(".robot-eye");
  const mouth = document.querySelector(".robot-mouth");
  const zzz = document.querySelector(".zzz");

  let awake = ![...eyes].some((eye) => eye.classList.contains("sleeping"));
  let smiling = false;
  let isLooking = false;

  function resetLookDirection() {
    eyes.forEach((eye) =>
      eye.classList.remove(
        "look-right",
        "look-left",
        "moon-phase",
        "blink",
        "wink"
      )
    );
    mouth.classList.remove("look-right", "look-left", "smiling");
    document.querySelector('.robot-face').classList.remove("look-right", "look-left");
  }

  function applyLookDirection(direction) {
    if (!awake || smiling) return;

    resetLookDirection();
    eyes.forEach((eye) => eye.classList.add(`look-${direction}`));
    mouth.classList.add(`look-${direction}`);
    document.querySelector('.robot-face').classList.add(`look-${direction}`);
    eyes.forEach((eye) => eye.classList.add(`blink`));
    
    // setTimeout(() => {
    //   if (awake && !smiling) resetLookDirection();
    // }, 650);
  }

  function revertToAwake() {
    awake = true;
    smiling = false;
    eyes.forEach((eye) => {
      eye.classList.remove("sleeping", "moon-phase", "wink");
      eye.style.animation = "";
      setTimeout(() => {
        if (!eye.classList.contains("moon-phase")) {
          eye.classList.add("blink");
        }
      }, 500);
    });
    mouth.classList.remove("sleeping", "smiling", "wink");
    zzz.style.display = "none";
    resetLookDirection();
  }

  document.addEventListener("keydown", (event) => {
    const leftEye = eyes[0];
    const rightEye = eyes[1];
    const key = event.key.toLowerCase();

    if (key === "w") {
      if (awake) {
        rightEye.classList.add("wink");
        leftEye.style.animation = "up-down 1s ";
        mouth.classList.add("wink");
        mouth.style.animation = "mouth-move 1s";
        setTimeout(revertToAwake, 2000);
      }
    } else if (key === "r") {
      revertToAwake();
    } else if (key === "z") {
      awake = false;
      smiling = false;
      eyes.forEach((eye) => {
        eye.classList.remove("blink", "moon-phase", "wink");
        eye.style.animation = "";
        setTimeout(() => {
          eye.classList.add("sleeping");
        }, 300);
      });
      setTimeout(() => {
        zzz.style.display = "block";
      }, 350);
      setTimeout(() => {
        mouth.classList.add("sleeping");
        mouth.classList.remove("smiling", "wink");
        resetLookDirection();
      }, 500);
    } else if (key === "h") {
      if (awake) {
        smiling = true;
        eyes.forEach((eye) => {
          eye.classList.add("moon-phase");
          eye.classList.remove("blink", "wink");
          eye.style.animation = "";
        });
        mouth.classList.add("smiling");
        zzz.style.display = "none";
        setTimeout(revertToAwake, 2000);
      }
    } else if (key === "arrowright") {
      if (awake) {
        applyLookDirection("right");
      }
    } else if (key === "arrowleft") {
      if (awake) {
        applyLookDirection("left");
      }
    } else {
      leftEye.style.animation = "";
      mouth.style.animation = "";
      rightEye.classList.remove("wink");
      mouth.classList.remove("wink");
    }
  });

  var ros = new ROSLIB.Ros({
    url: 'ws://localhost:9090'
  });

  var cmdVelListener = new ROSLIB.Topic({
    ros: ros,
    name: '/cmd_vel',
    messageType: 'geometry_msgs/msg/Twist'
  });

  let currentDirection = null;

  cmdVelListener.subscribe(function(message) {
    console.log("Received message on /cmd_vel:", message);

    if (message.angular.z > 0.1) {
        currentDirection = 'left';
    } else if (message.angular.z < -0.1) {
        currentDirection = 'right';
    } else if (message.angular.z == 0){
        resetLookDirection();
        currentDirection = null;
    }

    if (currentDirection) {
        applyLookDirection(currentDirection);
    }
  });
  setInterval(function() {
    if (currentDirection) {
        applyLookDirection(currentDirection);
    }
  }, 100);
});
