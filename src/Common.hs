{-# LANGUAGE OverloadedRecordDot #-}
{-# LANGUAGE NoFieldSelectors #-}

module Common
( Triple (..), Body(..)
, tripleAdd, tripleSub, tripleScale, tripleSquaredLength, tripleZero
, g, Implementation (..), Settings (..)
) where

data Triple = Triple !Double !Double !Double deriving (Show, Eq)

-- Adds together two Triples
tripleAdd :: Triple -> Triple -> Triple
tripleAdd (Triple ax ay az) (Triple bx by bz) = Triple (ax+bx) (ay+by) (az+bz)

-- Subtracts one Triple from another
tripleSub :: Triple -> Triple -> Triple
tripleSub (Triple ax ay az) (Triple bx by bz) = Triple (ax-bx) (ay-by) (az-bz)

-- Scales a Triple by a double
tripleScale :: Double -> Triple -> Triple
tripleScale scalar (Triple px py pz) = Triple (px*scalar) (py*scalar) (pz*scalar)

-- Gives the squared length of a triple vector
tripleSquaredLength :: Triple -> Double
tripleSquaredLength (Triple px py pz) = px * px + py * py + pz * pz

data Body = Body
  { pos :: !Triple
  , vel :: !Triple
  , acc :: !Triple
  , mass :: !Double
  } deriving (Show, Eq)

-- For use in empty triples
tripleZero :: Triple
tripleZero = Triple 0 0 0

-- Constants
g :: Double
g = 1

-- Which implementation is being used
data Implementation = BarnesHut | Simple deriving (Show, Eq)

data Settings = Settings
  { implementation :: !Implementation
  , inputPath :: !FilePath
  , outputPath :: !FilePath
  , theta :: !Double
  , eps :: !Double
  , dt :: !Double
  , parallelBuildDepth :: !Int
  , chunkSize :: !Int
  , steps :: !Int
  , snapshots :: !Int
  } deriving Show
