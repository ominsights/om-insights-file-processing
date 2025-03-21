import os
import shutil
import subprocess
import logging
from dependency_injector.wiring import inject

# ✅ Configure Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@inject
def lambda_handler(event, context):
    """Lambda Function - Deletes all contents inside /mnt/efs but keeps /mnt/efs itself."""
    efs_path = "/mnt/efs/"

    try:
        logger.info("🚀 Lambda Execution Started.")

        # ✅ Ensure `/mnt/efs/` exists before deleting anything
        if not os.path.exists(efs_path):
            os.makedirs(efs_path)
            logger.info(f"✅ Created missing EFS directory: {efs_path}")
        else:
            logger.info(f"✅ EFS directory exists: {efs_path}")

        # ✅ Delete everything inside `/mnt/efs/` while keeping `/mnt/efs/`
        for item in os.listdir(efs_path):
            item_path = os.path.join(efs_path, item)
            try:
                if os.path.isfile(item_path) or os.path.islink(item_path):
                    os.unlink(item_path)  # Delete file or symbolic link
                    logger.info(f"🗑️ Deleted file: {item_path}")
                elif os.path.isdir(item_path):
                    shutil.rmtree(item_path)  # Delete directory
                    logger.info(f"🗑️ Deleted directory: {item_path}")
            except Exception as delete_error:
                logger.error(f"❌ Failed to delete {item_path}: {delete_error}")

        # ✅ Verify cleanup and output only `/mnt/efs/`
        remaining_contents = os.listdir(efs_path)
        logger.info(f"📂 Remaining contents of /mnt/efs/ (should be empty): {remaining_contents}")

        output = subprocess.run(["ls", "-lah", "/mnt/efs/"], capture_output=True, text=True)
        logger.info(f"✅ Final output of /mnt/efs/: \n{output.stdout.strip()}")

        return {
            "status": "success",
            "message": "✅ Cleanup complete. /mnt/efs/ is now empty.",
            "output": output.stdout.strip()
        }

    except Exception as e:
        logger.error(f"❌ Error during Lambda execution: {str(e)}")
        return {"status": "error", "message": str(e)}
